from __future__ import annotations

import re
from pathlib import Path

import pytest

from expense import data


def test_policies_are_found_by_keyword():
    [first, *_] = data.search_policies("ホテルの上限を教えて")
    assert first["id"] == "POL-002"


def test_unrelated_query_finds_nothing():
    assert data.search_policies("今日の天気は？") == []


def test_results_are_ordered_by_score_then_id():
    ids = [p["id"] for p in data.search_policies("出張のタクシー交通費")]
    assert ids == ["POL-001", "POL-002"]


def test_search_respects_the_limit():
    assert len(data.search_policies("交通費 宿泊 会食 領収書 期限", limit=2)) == 2


def test_application_lookup():
    application = data.get_application("APP-0002")
    assert application is not None
    assert application["status"] == "差戻し"
    assert data.get_application("APP-9999") is None


def test_applications_are_listed_per_applicant():
    assert [a["id"] for a in data.list_applications("user-a")] == ["APP-0001", "APP-0002"]
    assert [a["id"] for a in data.list_applications("user-b")] == ["APP-0003", "APP-0004"]
    assert data.list_applications("nobody") == []


def test_loaders_return_copies():
    data.load_policies()[0]["title"] = "changed"
    assert data.load_policies()[0]["title"] != "changed"


@pytest.mark.parametrize("name", ["policies.json", "applications.json"])
def test_data_contains_no_identifiers(name):
    text = (Path(data.__file__).parent / name).read_text(encoding="utf-8")
    assert "@" not in text
    assert "projects/" not in text
    assert not re.search(r"\d{12,}", text)
