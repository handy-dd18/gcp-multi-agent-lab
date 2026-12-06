from __future__ import annotations

import json

import pytest

from experiments import tmp_resources as tmp


def runner(sql=(), alloy=()):
    def run(args: list[str]) -> str:
        return json.dumps(list(sql if args[0] == "sql" else alloy))

    return run


def test_check_passes_when_nothing_remains():
    tmp.check(runner())


def test_check_fails_and_names_what_remains():
    with pytest.raises(tmp.LeftoverError, match="lab-a02-tasks"):
        tmp.check(runner(sql=[{"name": "lab-a02-tasks"}]))


def test_create_stops_before_apply_when_a_resource_remains():
    applied = []
    with pytest.raises(tmp.LeftoverError):
        tmp.create(runner(alloy=[{"name": "old"}]), apply=lambda: applied.append(1))
    assert applied == []


def test_create_applies_and_prints_destroy_command_and_hours():
    applied = []
    message = tmp.create(runner(), apply=lambda: applied.append(1))
    assert applied == [1]
    assert "make tmp-destroy" in message and "hours" in message


def test_a_failed_listing_is_not_read_as_nothing_left():
    def broken(args: list[str]) -> str:
        raise RuntimeError("gcloud failed")

    with pytest.raises(RuntimeError):
        tmp.check(broken)
