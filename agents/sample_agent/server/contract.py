"""Agent Runtime custom-container contract.

Single source of truth for the class methods that the container serves and
that are declared to Agent Runtime at deploy time (`class_methods`).
The SDK (`client.runtimes.get(...)`) generates client-side methods from this
declaration, and the server rejects anything not listed here.

api_mode routing (Agent Runtime -> container):
  ""/"async"              -> POST /api/reasoning_engine
  "stream"/"async_stream" -> POST /api/stream_reasoning_engine
"""

from __future__ import annotations

UNARY_MODES = ("", "async")
STREAM_MODES = ("stream", "async_stream")

CLASS_METHODS: tuple[dict[str, str], ...] = (
    {"api_mode": "", "name": "get_session"},
    {"api_mode": "", "name": "list_sessions"},
    {"api_mode": "", "name": "create_session"},
    {"api_mode": "", "name": "delete_session"},
    {"api_mode": "async", "name": "async_get_session"},
    {"api_mode": "async", "name": "async_list_sessions"},
    {"api_mode": "async", "name": "async_create_session"},
    {"api_mode": "async", "name": "async_delete_session"},
    {"api_mode": "async", "name": "async_add_session_to_memory"},
    {"api_mode": "async", "name": "async_search_memory"},
    {"api_mode": "stream", "name": "stream_query"},
    {"api_mode": "async_stream", "name": "async_stream_query"},
    {"api_mode": "async_stream", "name": "streaming_agent_run_with_events"},
)

UNARY_METHODS = frozenset(m["name"] for m in CLASS_METHODS if m["api_mode"] in UNARY_MODES)
STREAM_METHODS = frozenset(m["name"] for m in CLASS_METHODS if m["api_mode"] in STREAM_MODES)

ROUTE_HEALTH = "/"
ROUTE_UNARY = "/api/reasoning_engine"
ROUTE_STREAM = "/api/stream_reasoning_engine"
