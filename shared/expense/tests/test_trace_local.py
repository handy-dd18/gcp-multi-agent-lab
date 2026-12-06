from experiments.trace_local import summarize


def span(trace, sid, parent, service):
    return {"trace_id": trace, "span_id": sid, "parent_id": parent, "service": service, "name": "x"}


def test_summarize_groups_by_trace_and_counts_orphans():
    spans = [
        span("t1", "a", None, "orchestrator"),
        span("t1", "b", "a", "policy_agent"),
        span("t2", "c", "missing", "status_agent"),
    ]
    result = summarize(spans)
    assert result["trace_count"] == 2
    first, second = result["traces"]
    assert first["services"] == ["orchestrator", "policy_agent"] and first["orphans"] == 0
    assert second["orphans"] == 1 and second["roots"] == 0
