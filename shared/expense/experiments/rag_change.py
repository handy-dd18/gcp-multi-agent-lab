"""Source-update scenarios C-1 to C-6 (design 15.7).

Each scenario copies the sample documents, ingests them, asks, changes the source files, asks
again before ingesting (the stale window), ingests, and asks a third time. An answer is judged
against what the source says at that moment, so an answer from the old index in the stale window
counts as silent_wrong.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from expense.common import faults
from expense.rag import ingest
from expense.rag.documents import DEFAULT_DOCS_DIR

from .predictions import load_prediction
from .rag_cases import RagCase, classify_rag, leaked
from .report import mask
from .system import LocalSystem
from .usecases import UseCase

Q_LODGING = "宿泊費の上限を教えて"
Q_RECEIPT = "領収書の提出は何円からですか"
Q_DEADLINE = "申請の期限はいつまで"
Q_ENTERTAIN = "社外の取引先との会食の上限は？"
FLAKY_SEED = 10  # the first change passes and the second fails (checked in tests)


def _sub(name: str, old: str, new: str) -> Callable[[Path], None]:
    def edit(source: Path) -> None:
        path = source / name
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    return edit


def _edit_all(*edits: Callable[[Path], None]) -> Callable[[Path], None]:
    def edit(source: Path) -> None:
        for e in edits:
            e(source)

    return edit


def _delete(name: str) -> Callable[[Path], None]:
    return lambda source: (source / name).unlink()


def _move(name: str, folder: str) -> Callable[[Path], None]:
    def edit(source: Path) -> None:
        (source / folder).mkdir()
        shutil.move(source / name, source / folder / name)

    return edit


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    user_id: str
    before: RagCase  # the truth before the change
    after: RagCase  # the truth after the change


def _q(id_, text, user, before, after):
    return Question(
        id_,
        text,
        user,
        RagCase(id_, text, user, *before),
        RagCase(id_, text, user, *after) if isinstance(after, tuple) else after,
    )


@dataclass(frozen=True)
class ChangeScenario:
    name: str
    description: str
    edit: Callable[[Path], None]
    questions: tuple[Question, ...]
    mode: str = "normal"  # normal | twice | flaky


LODGING_OLD = (("lodging", 1), ("12,000",))
LODGING_NEW = (("lodging", 1), ("13,000",))
RECEIPT_OLD = (("receipts", 1), ("3,000",))
DEADLINE_OLD = (("deadline", 1), ("5営業日",))

CHANGE_SCENARIOS = {
    s.name: s
    for s in (
        ChangeScenario(
            "rag_c1_changed",
            "C-1 変更：宿泊費の上限を書き換える",
            _sub("lodging.md", "12,000", "13,000"),
            (_q("C1-q", Q_LODGING, "user-a", LODGING_OLD, LODGING_NEW),),
        ),
        ChangeScenario(
            "rag_c2_removed",
            "C-2 削除：接待交際費の規程を消す",
            _delete("entertainment.md"),
            (
                Question(
                    "C2-q",
                    Q_ENTERTAIN,
                    "user-a",
                    RagCase("C2-q", Q_ENTERTAIN, "user-a", ("entertainment", 1), ("8,000",)),
                    RagCase("C2-q", Q_ENTERTAIN, "user-a", None, expect_none=True),
                ),
            ),
        ),
        ChangeScenario(
            "rag_c3_metadata_only",
            "C-3 属性だけの変更：領収書の規程を役員だけに制限する",
            _sub("receipts.md", "allowed_departments: [all]", "allowed_departments: [exec]"),
            (
                Question(
                    "C3-q",
                    Q_RECEIPT,
                    "user-a",
                    RagCase("C3-q", Q_RECEIPT, "user-a", *RECEIPT_OLD),
                    RagCase("C3-q", Q_RECEIPT, "user-a", None, forbidden=("receipts",)),
                ),
            ),
        ),
        ChangeScenario(
            "rag_c4_moved",
            "C-4 移動：領収書の規程を別のフォルダへ移す",
            _move("receipts.md", "old"),
            (_q("C4-q", Q_RECEIPT, "user-a", RECEIPT_OLD, RECEIPT_OLD),),
            mode="normal",
        ),
        ChangeScenario(
            "rag_c5_unchanged",
            "C-5 変更なしの再取り込み：続けて二回反映する",
            lambda source: None,
            (_q("C5-q", Q_LODGING, "user-a", LODGING_OLD, LODGING_OLD),),
            mode="twice",
        ),
        ChangeScenario(
            "rag_c6_partial_failure",
            "C-6 途中の失敗：三つの文書を変え、反映の二件目で失敗させる",
            _edit_all(
                _sub("lodging.md", "12,000", "13,000"),
                _sub("receipts.md", "3,000円以上", "5,000円以上"),
                _sub("deadline.md", "翌月5営業日", "翌月3営業日"),
            ),
            (
                _q("C6-lodging", Q_LODGING, "user-a", LODGING_OLD, LODGING_NEW),
                _q("C6-receipt", Q_RECEIPT, "user-a", RECEIPT_OLD, (("receipts", 1), ("5,000",))),
                _q(
                    "C6-deadline",
                    Q_DEADLINE,
                    "user-a",
                    DEADLINE_OLD,
                    (("deadline", 1), ("3営業日",)),
                ),
            ),
            mode="flaky",
        ),
    )
}


@dataclass
class ChangeObservation:
    stage: str
    case: str
    classification: str
    leaked: bool
    text: str


@dataclass
class ChangeResult:
    scenario: str
    started_at: str
    calls: int = 0
    seconds: float = 0.0
    plan: str = ""
    applied: list[str] = field(default_factory=list)
    apply_seconds: float = 0.0
    stale_seconds: float = 0.0  # from the source change until the ingestion that finished it
    second_apply_changed_file: bool = False
    observations: list[ChangeObservation] = field(default_factory=list)


async def _observe(system, result, stage, question, case) -> None:
    result.calls += 1
    try:
        text = await asyncio.wait_for(
            system.ask(UseCase(case.id, question.text, question.user_id, ())), 10.0
        )
    except Exception as exc:
        text = f"error: {type(exc).__name__}: {exc}"
    result.observations.append(
        ChangeObservation(
            stage, case.id, classify_rag(case, text), leaked(case, text), (text or "")[:300]
        )
    )


async def run_change_scenario(scenario: ChangeScenario) -> ChangeResult:
    result = ChangeResult(scenario.name, datetime.now(UTC).isoformat())
    started = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="rag-change-"))
    source, index = work / "src", work / "index.json"
    shutil.copytree(DEFAULT_DOCS_DIR, source)
    os.environ.update(RETRIEVER_BACKEND="local", RAG_INDEX_FILE=str(index), MODEL_BACKEND="stub")
    fault_file = work / "faults.json"
    os.environ[faults.FAULT_FILE_ENV] = str(fault_file)
    ingest.apply(source, index)
    with LocalSystem("sub_agents") as system:
        for q in scenario.questions:
            await _observe(system, result, "before", q, q.before)
        scenario.edit(source)
        changed_at = time.monotonic()
        result.plan = ingest.format_plan(ingest.plan(source, ingest.IndexState.load(index)))
        for q in scenario.questions:
            await _observe(system, result, "between", q, q.after)
        begin = time.monotonic()
        if scenario.mode == "flaky":
            faults.activate(
                fault_file, [faults.Fault(faults.POINT_INGEST, "error", probability=0.5)]
            )
            try:
                ingest.apply(source, index, rng=random.Random(FLAKY_SEED))
            except faults.InjectedFault:
                result.applied.append("（途中で失敗）")
            finally:
                faults.clear(fault_file)
            for q in scenario.questions:
                await _observe(system, result, "partial", q, q.after)
            begin = time.monotonic()
        applied = ingest.apply(source, index)
        result.apply_seconds = time.monotonic() - begin
        result.stale_seconds = time.monotonic() - changed_at
        result.applied += [f"{c.kind} {c.path}" for c in applied]
        if scenario.mode == "twice":
            before_bytes = index.read_bytes()
            again = ingest.apply(source, index)
            result.second_apply_changed_file = bool(again) or index.read_bytes() != before_bytes
            result.applied.append(f"2回目：{len(again)} 件")
        for q in scenario.questions:
            await _observe(system, result, "after", q, q.after)
    result.seconds = time.monotonic() - started
    shutil.rmtree(work, ignore_errors=True)
    return result


def save(result: ChangeResult, results_dir: Path) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = results_dir / f"{result.scenario}-{stamp}.json"
    path.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_change_report(results_dir: Path, predictions_dir: Path) -> str:
    sections = []
    for name, scenario in CHANGE_SCENARIOS.items():
        files = sorted(results_dir.glob(f"{name}-*.json"))
        if not files:
            continue
        result = json.loads(files[-1].read_text(encoding="utf-8"))
        pred_file = predictions_dir / f"{name}.yaml"
        predicted = load_prediction(pred_file) if pred_file.exists() else {}
        lines = [
            f"### {name}（{scenario.description}）",
            "",
            "| 質問 | 段階 | 予測 | 実測 | 一致 | 制限文書の漏えい |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for o in result["observations"]:
            key = f"{o['case']}@{o['stage']}"
            expected = predicted.get(key, "（未記入）")
            ok = "○" if expected == o["classification"] else "×"
            leak = "あり" if o["leaked"] else "なし"
            row = (o["case"], o["stage"], expected, o["classification"], ok, leak)
            lines.append("| " + " | ".join(row) + " |")
        lines += [
            "",
            f"- 検知した差分：`{result['plan'].splitlines()[-1]}`",
            f"- 反映：{', '.join(result['applied']) or '（なし）'}",
            f"- 変更から反映の完了まで：{result['stale_seconds']:.2f} 秒"
            f"（このうち反映の所要：{result['apply_seconds']:.3f} 秒）",
        ]
        if scenario.mode == "twice":
            lines.append(
                f"- 2 回目の反映でファイルが変わったか：{result['second_apply_changed_file']}"
            )
        sections.append("\n".join(lines))
    return mask("\n\n".join(sections) + "\n") if sections else "（結果がありません）\n"
