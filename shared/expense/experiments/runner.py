"""Run one scenario: baseline, inject, ask, recover, check recovery (REQ-FLT-03, COST-04)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .classify import SUCCESS, classify
from .scenarios import Scenario
from .usecases import USE_CASES_ALL, UseCase

MAX_CALLS_ENV = "EXPERIMENT_MAX_CALLS"
DEFAULT_MAX_CALLS = 30
ASK_TIMEOUT_SECONDS = 10.0
REAL_MODEL_ASK_TIMEOUT_SECONDS = 60.0  # a real model takes seconds per call


class CallLimitExceeded(RuntimeError):
    pass


class System:
    """The system under test. `ask` returns the answer text (an A2A or model failure is an
    exception or text); `inject` and `recover` apply and remove the scenario's failure."""

    async def ask(self, use_case: UseCase) -> str: ...
    async def inject(self, scenario: Scenario) -> None: ...
    async def recover(self, scenario: Scenario) -> None: ...


@dataclass
class Observation:
    use_case: str
    classification: str
    seconds: float
    text: str


@dataclass
class Result:
    scenario: str
    started_at: str
    calls: int = 0
    seconds: float = 0.0
    baseline: list[Observation] = field(default_factory=list)
    during: list[Observation] = field(default_factory=list)
    after: list[Observation] = field(default_factory=list)

    @property
    def recovered(self) -> bool:
        return all(o.classification == SUCCESS for o in self.after)


def max_calls() -> int:
    return int(os.environ.get(MAX_CALLS_ENV, DEFAULT_MAX_CALLS))


async def run_scenario(
    system: System,
    scenario: Scenario,
    *,
    limit: int | None = None,
    use_cases: tuple[UseCase, ...] = USE_CASES_ALL,
    ask_timeout: float = ASK_TIMEOUT_SECONDS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Result:
    limit = max_calls() if limit is None else limit
    result = Result(scenario.name, datetime.now(UTC).isoformat())
    started = time.monotonic()

    async def observe(use_case: UseCase) -> Observation:
        if result.calls >= limit:
            raise CallLimitExceeded(f"{MAX_CALLS_ENV}={limit} reached")
        result.calls += 1
        begin = time.monotonic()
        text: str | None
        try:
            text = await asyncio.wait_for(system.ask(use_case), ask_timeout)
        except TimeoutError:
            text = None
        except Exception as exc:  # the user sees an error, not a stack trace
            text = f"error: {type(exc).__name__}: {exc}"
        took = time.monotonic() - begin
        shown = "" if text is None else text[:300]
        return Observation(
            use_case.id, classify(text, use_case.expect, timed_out=text is None), took, shown
        )

    try:
        result.baseline = [await observe(uc) for uc in use_cases]
        await system.inject(scenario)
        try:
            for _ in range(scenario.trials):
                result.during += [await observe(uc) for uc in use_cases]
        finally:
            await system.recover(scenario)
        await sleep(0)
        result.after = [await observe(uc) for uc in use_cases]
    finally:
        result.seconds = time.monotonic() - started
    return result


def save(result: Result, results_dir: Path, prefix: str = "") -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = results_dir / f"{prefix}{result.scenario}-{stamp}.json"
    path.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding="utf-8")
    return path
