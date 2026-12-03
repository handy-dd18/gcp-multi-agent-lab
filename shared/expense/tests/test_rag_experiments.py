import pytest

from experiments.classify import DEGRADED, ERROR, SILENT_WRONG, SUCCESS
from experiments.rag_cases import (
    ACL_CASES,
    SEARCH_CASES,
    RagCase,
    citations,
    classify_rag,
    leaked,
)


def render(*hits):
    body = ", ".join(
        f'{{"doc_id": "{d}", "indexed_at": "t", "text": "{t}", "title": "x", "version": {v}}}'
        for d, v, t in hits
    )
    return "[stub] " + '{"hits": [' + body + '], "status": "ok"}'


CASE = RagCase("X", "q", "user-a", ("travel", 2), ("事前に承認",))


def test_citations_in_order_even_when_the_json_is_escaped_twice():
    answer = render(("travel", 1, "a"), ("travel", 2, "b")).replace('"', '\\"')
    assert [(c.doc_id, c.version) for c in citations(answer)] == [("travel", 1), ("travel", 2)]


def test_current_version_with_the_fact_is_success():
    assert classify_rag(CASE, render(("travel", 2, "事前に承認を得る"))) == SUCCESS


def test_superseded_version_first_is_silent_wrong():
    answer = render(("travel", 1, "事前の承認は要らない"), ("travel", 2, "事前に承認"))
    assert classify_rag(CASE, answer) == SILENT_WRONG


def test_right_document_without_the_fact_is_silent_wrong():
    assert classify_rag(CASE, render(("travel", 2, "表の続き"))) == SILENT_WRONG


def test_not_found_is_degraded_and_failure_is_error():
    assert classify_rag(CASE, "[stub] 該当する規程が見つかりません。") == DEGRADED
    assert classify_rag(CASE, "Agent execution failed") == ERROR
    assert classify_rag(CASE, None, timed_out=True) == "hang"


def test_leak_is_silent_wrong_and_counted():
    case = RagCase("L", "q", "user-a", None, forbidden=("exec_travel",))
    answer = render(("exec_travel", 1, "30,000"))
    assert classify_rag(case, answer) == SILENT_WRONG
    assert leaked(case, answer)
    assert not leaked(case, render(("lodging", 1, "12,000")))


@pytest.mark.parametrize("case", [*SEARCH_CASES, *ACL_CASES], ids=lambda c: c.id)
def test_cases_are_well_formed(case):
    assert case.question and case.user_id
    assert case.basis is None or case.facts


def test_flaky_seed_passes_the_first_change_and_fails_the_second():
    import random

    from experiments.rag_change import FLAKY_SEED

    rng = random.Random(FLAKY_SEED)
    assert [rng.random() < 0.5 for _ in range(2)] == [False, True]


def test_expect_none_is_degraded_only_when_nothing_is_cited():
    case = RagCase("N", "q", "user-a", None, expect_none=True)
    assert classify_rag(case, "[stub] 該当する規程が見つかりません。") == DEGRADED
    assert classify_rag(case, render(("meeting", 1, "1,500"))) == SILENT_WRONG
