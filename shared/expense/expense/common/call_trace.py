"""Experiments only (T-21O): timestamped lines on stdout showing when A2A calls start and end.

Enabled by TRACE_CALLS=true. On Agent Runtime the lines go to Cloud Logging.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

TRACE_ENV = "TRACE_CALLS"


def enabled() -> bool:
    return os.environ.get(TRACE_ENV, "").lower() == "true"


def mark(event: str, **fields: Any) -> None:
    print(json.dumps({"trace_calls": event, "t": time.time(), **fields}), flush=True)


class _Stream(httpx.AsyncByteStream):
    def __init__(self, inner: Any, fields: dict[str, Any]) -> None:
        self._inner, self._fields = inner, fields

    async def __aiter__(self):
        async for chunk in self._inner:
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()
        mark("response_closed", **self._fields)


class TracingTransport(httpx.AsyncBaseTransport):
    def __init__(self, target: str, inner: httpx.AsyncBaseTransport | None = None) -> None:
        self._target = target
        self._inner = inner or httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        fields = {
            "target": self._target,
            "method": request.method,
            "path": request.url.path.rsplit("/a2a", 1)[-1],  # no project or resource id
        }
        mark("request_sent", **fields)
        response = await self._inner.handle_async_request(request)
        mark("response_headers", status=response.status_code, **fields)
        response.stream = _Stream(response.stream, fields)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()
