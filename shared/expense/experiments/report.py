"""Prediction vs measurement table in Markdown, with identifiers masked (REQ-PUB-02)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from .predictions import load_prediction
from .scenarios import SCENARIOS

_MASKS = (
    (re.compile(r"projects/[a-z][a-z0-9-]{4,}"), "projects/<PROJECT_ID>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<EMAIL>"),
    (re.compile(r"\b\d{12,}\b"), "<NUMBER>"),
)


def mask(text: str) -> str:
    for pattern, replacement in _MASKS:
        text = pattern.sub(replacement, text)
    return text


def latest_result(results_dir: Path, scenario: str, prefix: str = "") -> dict | None:
    files = sorted(results_dir.glob(f"{prefix}{scenario}-*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def trials_section(name: str, result: dict, predicted: dict) -> str:
    """A scenario asked many times: the count of each class per use case, and the success rate
    next to the predicted one (predictions/<scenario>.yaml: `success_rate: {UC-1: 0.25, ...}`)."""
    classes = ("success", "degraded", "error", "silent_wrong", "hang")
    counts: dict[str, dict[str, int]] = {}
    for obs in result["during"]:
        row = counts.setdefault(obs["use_case"], dict.fromkeys(classes, 0))
        row[obs["classification"]] += 1
    lines = [
        f"### {name}（{SCENARIOS[name].description}）",
        "",
        "| ユースケース | 予測の成功率 | 実測の成功率 | " + " | ".join(classes) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in classes) + " |",
    ]
    for uc, row in counts.items():
        total = sum(row.values())
        guess = predicted.get(uc)
        shown = "（未記入）" if guess is None else f"{guess:.2f}"
        lines.append(
            f"| {uc} | {shown} | {row['success'] / total:.2f}（{total}回） | "
            + " | ".join(str(row[c]) for c in classes)
            + " |"
        )
    lines += _footer(result)
    return "\n".join(lines)


def _footer(result: dict) -> list[str]:
    after = all(o["classification"] == "success" for o in result["after"])
    return [
        "",
        f"- 復旧後に正常へ戻ったか：{'はい' if after else 'いいえ'}",
        f"- 呼び出し回数：{result['calls']}、所要時間：{result['seconds']:.1f} 秒",
    ]


def scenario_section(name: str, result: dict, predicted: dict[str, str]) -> str:
    lines = [
        f"### {name}（{SCENARIOS[name].description}）",
        "",
        "| ユースケース | 予測 | 実測 | 一致 | 所要時間（秒） |",
        "| --- | --- | --- | --- | --- |",
    ]
    for obs in result["during"]:
        uc, actual = obs["use_case"], obs["classification"]
        expected = predicted.get(uc, "（未記入）")
        match = "○" if expected == actual else "×"
        lines.append(f"| {uc} | {expected} | {actual} | {match} | {obs['seconds']:.1f} |")
    lines += _footer(result)
    return "\n".join(lines)


def build_report(results_dir: Path, predictions_dir: Path, prefix: str = "") -> str:
    sections = []
    for name in SCENARIOS:
        result = latest_result(results_dir, name, prefix)
        if result is None:
            continue
        prediction_file = predictions_dir / f"{prefix}{name}.yaml"
        if SCENARIOS[name].trials > 1:
            rates = {}
            if prediction_file.exists():
                data = yaml.safe_load(prediction_file.read_text(encoding="utf-8")) or {}
                rates = data.get("success_rate", {})
            sections.append(trials_section(name, result, rates))
            continue
        predicted = load_prediction(prediction_file) if prediction_file.exists() else {}
        sections.append(scenario_section(name, result, predicted))
    return mask("\n\n".join(sections) + "\n") if sections else "（結果がありません）\n"
