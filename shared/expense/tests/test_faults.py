from __future__ import annotations

import pytest

from expense.common import faults
from expense.common.faults import Fault, InjectedFault, InjectedRateLimit


class FixedRng:
    def __init__(self, value: float) -> None:
        self.value = value

    def random(self) -> float:
        return self.value


def test_noop_when_fault_file_is_unset(monkeypatch):
    monkeypatch.delenv(faults.FAULT_FILE_ENV, raising=False)
    faults.inject(faults.POINT_MODEL)
    assert faults.load_faults() == []


def test_noop_when_fault_file_does_not_exist(fault_file):
    assert not fault_file.exists()
    faults.inject(faults.POINT_MODEL)


def test_activate_injects_and_clear_restores(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error", message="boom")])
    with pytest.raises(InjectedFault, match="boom"):
        faults.inject(faults.POINT_MODEL)

    faults.clear(fault_file)
    faults.inject(faults.POINT_MODEL)


def test_only_the_named_point_is_affected(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error")])
    faults.inject(faults.POINT_TASK_STORE)
    faults.inject(faults.POINT_SESSION_STORE)


def test_rate_limit_is_a_kind_of_injected_fault(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "rate_limit")])
    with pytest.raises(InjectedRateLimit) as info:
        faults.inject(faults.POINT_MODEL)
    assert isinstance(info.value, InjectedFault)
    assert info.value.point == faults.POINT_MODEL


def test_delay_sleeps_instead_of_raising(fault_file, monkeypatch):
    slept = []
    monkeypatch.setattr(faults.time, "sleep", slept.append)
    faults.activate(fault_file, [Fault(faults.POINT_A2A_SERVER, "delay", seconds=2.5)])
    faults.inject(faults.POINT_A2A_SERVER)
    assert slept == [2.5]


async def test_ainject_delay_awaits_sleep(fault_file, monkeypatch):
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(faults.asyncio, "sleep", fake_sleep)
    faults.activate(fault_file, [Fault(faults.POINT_A2A_SERVER, "delay", seconds=4)])
    await faults.ainject(faults.POINT_A2A_SERVER)
    assert slept == [4]


async def test_ainject_raises(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_SESSION_STORE, "error")])
    with pytest.raises(InjectedFault):
        await faults.ainject(faults.POINT_SESSION_STORE)


def test_probability_decides_whether_the_fault_fires(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error", probability=0.5)])
    faults.inject(faults.POINT_MODEL, rng=FixedRng(0.9))
    with pytest.raises(InjectedFault):
        faults.inject(faults.POINT_MODEL, rng=FixedRng(0.1))


def test_probability_zero_never_fires(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error", probability=0.0)])
    faults.inject(faults.POINT_MODEL, rng=FixedRng(0.0))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"point": "unknown", "kind": "error"},
        {"point": faults.POINT_MODEL, "kind": "explode"},
        {"point": faults.POINT_MODEL, "kind": "error", "probability": 1.5},
        {"point": faults.POINT_MODEL, "kind": "delay", "seconds": -1},
    ],
)
def test_invalid_faults_are_rejected(kwargs):
    with pytest.raises(ValueError):
        Fault(**kwargs)


def test_invalid_json_is_reported(fault_file):
    fault_file.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        faults.load_faults()


def test_activate_leaves_only_the_fault_file(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error")])
    assert [p.name for p in fault_file.parent.iterdir()] == [fault_file.name]


def test_faults_round_trip_through_the_file(fault_file):
    original = [
        Fault(faults.POINT_MODEL, "rate_limit"),
        Fault(faults.POINT_A2A_SERVER, "delay", seconds=1.5, probability=0.25, message="slow"),
    ]
    faults.activate(fault_file, original)
    assert faults.load_faults() == original


async def test_fault_with_a_target_hits_only_that_agent(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_MODEL, "error", target="status_agent")])
    await faults.ainject(faults.POINT_MODEL, target="policy_agent")  # not hit
    await faults.ainject(faults.POINT_MODEL)  # no target: not hit
    with pytest.raises(faults.InjectedFault):
        await faults.ainject(faults.POINT_MODEL, target="status_agent")


def test_drop_is_ignored_by_inject_and_reported_by_dropped(fault_file):
    faults.activate(fault_file, [Fault(faults.POINT_SESSION_STORE, "drop", target="append_event")])
    faults.inject(faults.POINT_SESSION_STORE, target="append_event")
    assert faults.dropped(faults.POINT_SESSION_STORE, target="append_event")
    assert not faults.dropped(faults.POINT_SESSION_STORE, target="get_session")
    assert not faults.dropped(faults.POINT_MODEL)


async def test_session_fault_can_target_one_operation(fault_file):
    from google.adk.events.event import Event

    from expense.common.state import build_session_service

    service = build_session_service()
    session = await service.create_session(app_name="a", user_id="u")
    faults.activate(fault_file, [Fault(faults.POINT_SESSION_STORE, "error", target="append_event")])
    assert await service.get_session(app_name="a", user_id="u", session_id=session.id)
    with pytest.raises(InjectedFault):
        await service.append_event(session, Event(author="user"))


async def test_dropped_write_is_not_stored_and_reports_success(fault_file):
    from google.adk.events.event import Event

    from expense.common.state import build_session_service

    service = build_session_service()
    session = await service.create_session(app_name="a", user_id="u")
    faults.activate(fault_file, [Fault(faults.POINT_SESSION_STORE, "drop", target="append_event")])
    await service.append_event(session, Event(author="user"))
    faults.clear(fault_file)
    stored = await service.get_session(app_name="a", user_id="u", session_id=session.id)
    assert stored.events == []
