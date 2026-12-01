"""Prediction vs measurement table in Markdown, with identifiers masked (REQ-PUB-02)."""

from __future__ import annotations

import json
import re
from pathlib import Path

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


def latest_result(results_dir: Path, scenario: str) -> dict | None:
    files = sorted(results_dir.glob(f"{scenario}-*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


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
    after = all(o["classification"] == "success" for o in result["after"])
    lines += [
        "",
        f"- 復旧後に正常へ戻ったか：{'はい' if after else 'いいえ'}",
        f"- 呼び出し回数：{result['calls']}、所要時間：{result['seconds']:.1f} 秒",
    ]
    return "\n".join(lines)


def build_report(results_dir: Path, predictions_dir: Path) -> str:
    sections = []
    for name in SCENARIOS:
        result = latest_result(results_dir, name)
        if result is None:
            continue
        prediction_file = predictions_dir / f"{name}.yaml"
        predicted = load_prediction(prediction_file) if prediction_file.exists() else {}
        sections.append(scenario_section(name, result, predicted))
    return mask("\n\n".join(sections) + "\n") if sections else "（結果がありません）\n"
