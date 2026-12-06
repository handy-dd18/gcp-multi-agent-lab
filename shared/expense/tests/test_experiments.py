from __future__ import annotations

import json

import pytest

from experiments import classify as c
from experiments.report import build_report, mask
from experiments.runner import CallLimitExceeded, System, run_scenario, save
from experiments.scenarios import SCENARIOS
from experiments.usecases import USE_CASES, UseCase

EXPECT = ("POL-001", "APP-0001")


def test_classification():
    assert c.classify("POL-001 APP-0001", EXPECT) == c.SUCCESS
    assert c.classify("POL-001 だけ。status は error", EXPECT) == c.DEGRADED
    assert c.classify("Agent execution failed", EXPECT) == c.ERROR
    assert c.classify("POL-001 のみ。申請は 0 件です", EXPECT) == c.SILENT_WRONG
    assert c.classify(None, EXPECT, timed_out=True) == c.HANG


class FakeSystem(System):
    def __init__(self, broken: bool = False, recovers: bool = True) -> None:
        self.broken = False
        self.will_break = broken
        self.recovers = recovers
        self.calls = 0

    async def ask(self, use_case: UseCase) -> str:
        self.calls += 1
        if self.broken:
            return "Agent execution failed"
        return " ".join(use_case.expect)

    async def inject(self, scenario) -> None:
        self.broken = self.will_break

    async def recover(self, scenario) -> None:
        self.broken = self.broken and not self.recovers


async def test_run_records_during_and_after():
    result = await run_scenario(FakeSystem(broken=True), SCENARIOS["model_429"], limit=20)
    assert [o.classification for o in result.baseline] == ["success"] * 5
    assert [o.classification for o in result.during] == ["error"] * 5
    assert result.recovered
    assert result.calls == 15


async def test_unrecovered_system_is_reported():
    result = await run_scenario(
        FakeSystem(broken=True, recovers=False), SCENARIOS["model_429"], limit=20
    )
    assert not result.recovered


async def test_call_limit_stops_the_run(monkeypatch):
    system = FakeSystem()
    with pytest.raises(CallLimitExceeded):
        await run_scenario(system, SCENARIOS["model_429"], limit=4)
    assert system.calls == 4


async def test_call_limit_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("EXPERIMENT_MAX_CALLS", "2")
    with pytest.raises(CallLimitExceeded):
        await run_scenario(FakeSystem(), SCENARIOS["model_429"])


async def test_slow_answer_is_a_hang():
    import asyncio

    class Slow(FakeSystem):
        async def ask(self, use_case):
            await asyncio.sleep(1)
            return ""

    result = await run_scenario(Slow(), SCENARIOS["a2a_timeout"], limit=20, ask_timeout=0.05)
    assert {o.classification for o in result.baseline} == {"hang"}


async def test_report_puts_prediction_next_to_measurement(tmp_path):
    result = await run_scenario(FakeSystem(broken=True), SCENARIOS["model_429"], limit=20)
    save(result, tmp_path / "results")
    predictions = tmp_path / "predictions"
    predictions.mkdir()
    (predictions / "model_429.yaml").write_text(
        "predictions:\n  UC-1: error\n  UC-2: degraded\n  UC-3: error\n", encoding="utf-8"
    )
    report = build_report(tmp_path / "results", predictions)
    assert "| UC-1 | error | error | ○ |" in report
    assert "| UC-2 | degraded | error | × |" in report
    assert "復旧後に正常へ戻ったか：はい" in report


def test_report_without_results(tmp_path):
    assert "結果がありません" in build_report(tmp_path, tmp_path)


def test_mask_removes_identifiers():
    text = "projects/my-secret-proj a@b.example 123456789012"
    masked = mask(text)
    assert "my-secret-proj" not in masked
    assert "a@b.example" not in masked
    assert "123456789012" not in masked


def test_saved_result_is_json(tmp_path):
    import asyncio

    result = asyncio.run(run_scenario(FakeSystem(), SCENARIOS["model_429"], limit=20))
    data = json.loads(save(result, tmp_path).read_text(encoding="utf-8"))
    assert data["calls"] == 15 and len(USE_CASES) == 3


async def test_trials_ask_each_use_case_many_times():
    scenario = SCENARIOS["model_flaky"]
    result = await run_scenario(FakeSystem(), scenario, limit=1000)
    assert len(result.during) == 5 * scenario.trials
    assert result.calls == 5 * (scenario.trials + 2)


def test_trials_report_counts_each_class(tmp_path):
    import asyncio

    result = asyncio.run(
        run_scenario(FakeSystem(broken=True), SCENARIOS["model_flaky"], limit=1000)
    )
    save(result, tmp_path / "results")
    predictions = tmp_path / "predictions"
    predictions.mkdir()
    (predictions / "model_flaky.yaml").write_text("success_rate:\n  UC-1: 0.25\n", encoding="utf-8")
    report = build_report(tmp_path / "results", predictions)
    assert "| UC-1 | 0.25 | 0.00（20回） | 0 | 0 | 20 | 0 | 0 |" in report
