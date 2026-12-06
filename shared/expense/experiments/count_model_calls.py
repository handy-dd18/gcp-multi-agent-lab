"""T-15a: count the model calls one question makes, per use case (sub-agent mode, stub model).

The success rate of a use case under a probabilistic model failure is (1 - p) ** n, where n is
this count. `PYTHONPATH=. uv run python -m experiments.count_model_calls`
"""

from __future__ import annotations

import asyncio
from collections import Counter

from expense.common import faults, stub_model

from .system import LocalSystem
from .usecases import USE_CASES_ALL

calls: Counter[str] = Counter()
_original = faults.ainject


async def _spy(point, **kwargs):
    if point == faults.POINT_MODEL:
        calls[kwargs.get("target")] += 1
    return await _original(point, **kwargs)


async def main() -> None:
    stub_model.faults.ainject = _spy  # the stub model checks the fault point on every call
    with LocalSystem(mode="sub_agents") as system:
        for use_case in USE_CASES_ALL:
            calls.clear()
            await system.ask(use_case)
            print(use_case.id, dict(calls), "total", sum(calls.values()))


if __name__ == "__main__":
    asyncio.run(main())
