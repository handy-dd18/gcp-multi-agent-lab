"""Two local probes with the stub model.

    PYTHONPATH=. uv run python -m experiments.probe_timeouts timeout --out <file.jsonl>
    PYTHONPATH=. uv run python -m experiments.probe_timeouts overrun --out <file.jsonl>

`timeout`: an injected delay of 25 s against A2A timeouts below and above 15 s, injected before the
specialist's response starts (a2a_server) or inside its model calls (after the stream starts).
`overrun`: what happens after the wait limit when the session store silently drops writes.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import threading
import time
from collections import Counter

import expense.common.stub_model as stub_model
from expense.common import faults

from .classify import classify
from .system import LocalSystem
from .usecases import USE_CASES_ALL

DELAY = 25.0
POINTS = {
    "a2a_server": faults.Fault(faults.POINT_A2A_SERVER, "delay", seconds=DELAY),
    "specialist_model": faults.Fault(
        faults.POINT_MODEL, "delay", seconds=DELAY, target="policy_agent"
    ),
}


async def ask(system: LocalSystem, use_case, limit: float) -> dict:
    begin = time.monotonic()
    try:
        text = await asyncio.wait_for(system.ask(use_case), limit)
    except TimeoutError:
        text = None
    except Exception as exc:
        text = f"error: {type(exc).__name__}: {exc}"
    return {
        "use_case": use_case.id,
        "limit": limit,
        "seconds": round(time.monotonic() - begin, 2),
        "classification": classify(text, use_case.expect, timed_out=text is None),
        "text": (text or "")[:200],
    }


def kill(system: LocalSystem) -> None:
    """A server still holding a delayed request does not stop on terminate."""
    for proc in system.procs.values():
        proc.kill()


async def timeout_probe(write) -> None:
    for point, fault in POINTS.items():
        for timeout in (3, 12, 20):
            with LocalSystem(a2a_timeout=timeout) as system:
                faults.activate(system.fault_file, [fault])
                row = await ask(system, USE_CASES_ALL[0], 90)
                kill(system)
            write({"point": point, "a2a_timeout": timeout, **row})
    with LocalSystem(a2a_timeout=20) as system:
        faults.activate(system.fault_file, [POINTS["a2a_server"]])
        for use_case in USE_CASES_ALL:
            row = await ask(system, use_case, 10)
            write({"point": "a2a_server", "a2a_timeout": 20, **row})
        kill(system)


async def overrun_probe(write) -> None:
    original = stub_model.StubLlm.generate_content_async
    begin = 0.0
    calls: list[float] = []
    gaps: list[float] = []

    async def spy(self, llm_request, stream=False):
        calls.append(round(time.monotonic() - begin, 2))
        async for response in original(self, llm_request, stream):
            yield response

    async def heartbeat() -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.05)
            now = time.monotonic()
            gaps.append(now - last)
            last = last_beat[0] = now

    stub_model.StubLlm.generate_content_async = spy
    # Where the main thread is while the event loop does not run (heartbeat older than 0.5 s).
    last_beat = [time.monotonic()]
    stacks: Counter[str] = Counter()
    main_thread = threading.main_thread().ident

    def sample() -> None:
        while True:
            time.sleep(0.2)
            if time.monotonic() - last_beat[0] < 0.5:
                continue
            frame = sys._current_frames()[main_thread]
            names = []
            while frame is not None:
                path = frame.f_code.co_filename.split("site-packages/")[-1]
                if "/asyncio/" not in path:
                    names.append(f"{path}:{frame.f_code.co_name}")
                frame = frame.f_back
            stacks[" < ".join(names[:6])] += 1

    threading.Thread(target=sample, daemon=True).start()
    with LocalSystem() as system:
        for use_case in USE_CASES_ALL[:1] * 3:
            faults.activate(
                system.fault_file, [faults.Fault("session_store", "drop", target="append_event")]
            )
            calls.clear()
            gaps.clear()
            stacks.clear()
            last_beat[0] = time.monotonic()
            beat = asyncio.create_task(heartbeat())
            begin = time.monotonic()
            task = asyncio.create_task(system.ask(use_case))
            done, _ = await asyncio.wait({task}, timeout=10)
            cancel_at = round(time.monotonic() - begin, 2)
            task.cancel()
            await asyncio.wait({task}, timeout=60)
            ended = round(time.monotonic() - begin, 2)
            if task.cancelled():
                how = "cancelled"
            elif not task.done():
                how = "still running"
            else:
                error = task.exception()
                how = f"{type(error).__name__}: {error}"[:200] if error else "returned"
            beat.cancel()
            before = [t for t in calls if t <= cancel_at]
            after = [t for t in calls if t > cancel_at]
            write(
                {
                    "cancel_at": cancel_at,
                    "ended_at": ended,
                    "ended_as": how,
                    "orchestrator_calls_before_cancel": len(before),
                    "orchestrator_calls_after_cancel": len(after),
                    "last_call_at": calls[-1] if calls else None,
                    "max_event_loop_gap": round(max(gaps), 2),
                    "blocked_stacks": stacks.most_common(4),
                }
            )
        kill(system)


async def response_probe(write) -> None:
    """Ask once without the wait limit and count what the first specialist sends back."""
    from google.adk.a2a.agent import _remote_a2a_agent as remote

    original = remote.build_a2a_response_log
    begin = time.monotonic()
    seen: list[dict] = []

    def spy(response):
        text = original(response)
        seen.append({"at": round(time.monotonic() - begin, 2), "log_chars": len(text)})
        raise_after = len(seen) >= 3
        if raise_after:
            raise RuntimeError("probe: enough responses")
        return text

    remote.build_a2a_response_log = spy
    with LocalSystem() as system:
        faults.activate(
            system.fault_file, [faults.Fault("session_store", "drop", target="append_event")]
        )
        begin = time.monotonic()
        try:
            await asyncio.wait_for(system.ask(USE_CASES_ALL[0]), 90)
        except Exception as exc:
            seen.append({"ended": f"{type(exc).__name__}: {exc}"[:200]})
        kill(system)
    write({"responses": seen})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("probe", choices=["timeout", "overrun", "response"])
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    with open(args.out, "a", encoding="utf-8") as out:

        def write(row: dict) -> None:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(json.dumps(row, ensure_ascii=False), flush=True)

        probes = {"timeout": timeout_probe, "overrun": overrun_probe, "response": response_probe}
        asyncio.run(probes[args.probe](write))


if __name__ == "__main__":
    main()
