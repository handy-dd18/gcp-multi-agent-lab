"""Optional tracing for the lab (T-23).

TRACE_DIR     : write finished spans of this process to <TRACE_DIR>/<service>.jsonl.
TRACE_PROPAGATION=true : also instrument httpx (caller injects traceparent) and Starlette
                (server extracts it). Without it, only what ADK and a2a-sdk do by themselves
                is in effect. Nothing happens when TRACE_DIR is unset.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

TRACE_DIR_ENV = "TRACE_DIR"
TRACE_PROPAGATION_ENV = "TRACE_PROPAGATION"


class JsonLinesExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        self.path = path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self.path.open("a", encoding="utf-8") as f:
            for s in spans:
                parent = s.parent.span_id if s.parent else None
                f.write(
                    json.dumps(
                        {
                            "service": s.resource.attributes.get("service.name"),
                            "name": s.name,
                            "kind": s.kind.name,
                            "trace_id": f"{s.context.trace_id:032x}",
                            "span_id": f"{s.context.span_id:016x}",
                            "parent_id": f"{parent:016x}" if parent else None,
                            "start_ns": s.start_time,
                            "end_ns": s.end_time,
                        }
                    )
                    + "\n"
                )
        return SpanExportResult.SUCCESS


def setup_tracing(service: str) -> bool:
    directory = os.environ.get(TRACE_DIR_ENV)
    if not directory:
        return False
    Path(directory).mkdir(parents=True, exist_ok=True)
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(
        SimpleSpanProcessor(JsonLinesExporter(Path(directory) / f"{service}.jsonl"))
    )
    trace.set_tracer_provider(provider)
    if os.environ.get(TRACE_PROPAGATION_ENV, "").lower() == "true":
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

        HTTPXClientInstrumentor().instrument()
    return True


def instrument_server(app: Any) -> None:
    if (
        os.environ.get(TRACE_DIR_ENV)
        and os.environ.get(TRACE_PROPAGATION_ENV, "").lower() == "true"
    ):
        from opentelemetry.instrumentation.starlette import StarletteInstrumentor

        StarletteInstrumentor.instrument_app(app)
