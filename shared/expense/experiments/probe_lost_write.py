"""T-15b probe: what the model receives when the session store silently drops writes.

Runs in one process (sub-agent mode), counts the model calls and prints the contents the model
was given. `PYTHONPATH=. uv run python -m experiments.probe_lost_write`
"""

from __future__ import annotations

import asyncio
from collections import Counter

import expense.common.stub_model as stub_model
from expense.common import faults

from .system import LocalSystem
from .usecases import USE_CASES_ALL

calls: Counter[str] = Counter()
first_requests: list[tuple[str, int]] = []
_original = stub_model.StubLlm.generate_content_async


async def _spy(self, llm_request, stream=False):
    calls[self.owner] += 1
    if len(first_requests) < 3:
        first_requests.append((self.owner, len(llm_request.contents)))
    async for response in _original(self, llm_request, stream):
        yield response


async def main() -> None:
    stub_model.StubLlm.generate_content_async = _spy
    with LocalSystem(mode="sub_agents") as system:
        faults.activate(
            system.fault_file, [faults.Fault("session_store", "drop", target="append_event")]
        )
        try:
            await asyncio.wait_for(system.ask(USE_CASES_ALL[0]), 30)
        except Exception as exc:
            print("raised:", type(exc).__name__, str(exc)[:120])
    print("model calls:", dict(calls))
    print("(owner, number of contents) of the first requests:", first_requests)


if __name__ == "__main__":
    asyncio.run(main())
