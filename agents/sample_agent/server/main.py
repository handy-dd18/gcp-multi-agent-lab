"""HTTP server implementing the Agent Runtime custom-container contract.

- GET  /                             health check (liveness / readiness)
- POST /api/reasoning_engine         unary class methods  -> {"output": ...}
- POST /api/stream_reasoning_engine  streaming class methods -> NDJSON {"output": ...}

Request body for both POST routes: {"class_method": "<name>", "input": {...}}
"""

from __future__ import annotations

import inspect
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from .contract import ROUTE_HEALTH, ROUTE_STREAM, ROUTE_UNARY, STREAM_METHODS, UNARY_METHODS

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("sample_agent.server")


def _default_factory() -> Any:
    from .adk import build_adk_app

    return build_adk_app()


def create_app(adk_app_factory: Callable[[], Any] = _default_factory) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        adk_app = adk_app_factory()
        if hasattr(adk_app, "set_up"):
            adk_app.set_up()
        app.state.adk_app = adk_app
        # AdkApp silently falls back to in-memory services, so record what is in use.
        services = getattr(adk_app, "_tmpl_attrs", {})
        for key in ("session_service", "memory_service"):
            logger.info("%s: %s", key, type(services.get(key)).__name__)
        logger.info("ADK app is ready")
        yield

    app = FastAPI(title="sample-agent", lifespan=lifespan)

    @app.get(ROUTE_HEALTH)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(ROUTE_UNARY)
    async def query(request: Request) -> JSONResponse:
        method, payload = await _resolve(request, UNARY_METHODS)
        try:
            if inspect.iscoroutinefunction(method):
                output = await method(**payload)
            else:  # Sync methods (e.g. create_session) must not block the event loop.
                output = await run_in_threadpool(method, **payload)
        except Exception as e:
            logger.exception("class method failed")
            raise HTTPException(status_code=500, detail=str(e)) from e
        return JSONResponse(content=jsonable_encoder({"output": output}))

    @app.post(ROUTE_STREAM)
    async def stream_query(request: Request) -> StreamingResponse:
        method, payload = await _resolve(request, STREAM_METHODS)
        # Arguments were validated in _resolve; failures while iterating are reported in-band.
        return StreamingResponse(_ndjson(lambda: method(**payload)), media_type="application/json")

    return app


async def _resolve(request: Request, allowed: frozenset[str]) -> tuple[Callable, dict]:
    try:
        body = await request.json()
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail="Request body must be JSON") from e
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")
    name = body.get("class_method")
    if name not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported class_method: {name!r}")
    payload = body.get("input") or {}
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="'input' must be a JSON object")
    method = getattr(request.app.state.adk_app, name, None)
    if method is None:
        raise HTTPException(status_code=501, detail=f"class_method not implemented: {name!r}")
    # Validate arguments up front so that TypeErrors raised *inside* the method are not
    # misreported as client errors.
    try:
        inspect.signature(method).bind(**payload)
    except TypeError as e:
        raise HTTPException(status_code=400, detail=f"Invalid input: {e}") from e
    return method, payload


async def _ndjson(call: Callable[[], Any]) -> AsyncIterator[str]:
    def line(obj: Any) -> str:
        return json.dumps(jsonable_encoder(obj), ensure_ascii=False) + "\n"

    try:
        output = call()
        if inspect.isawaitable(output):
            output = await output
        if hasattr(output, "__aiter__"):
            async for chunk in output:
                yield line({"output": chunk})
        elif hasattr(output, "__iter__") and not isinstance(output, (str, bytes, dict)):
            # Sync generators (e.g. AdkApp.stream_query) block; run them off the event loop.
            async for chunk in iterate_in_threadpool(output):
                yield line({"output": chunk})
        else:
            yield line({"output": output})
    except Exception as e:  # Headers are already sent; report the error in-band.
        logger.exception("stream failed")
        yield line({"error": str(e)})


app = create_app()
