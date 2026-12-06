"""Model selection shared by all roles (design 5)."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncGenerator
from pathlib import Path

from google.adk.models import BaseLlm, Gemini
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse

from . import faults
from .stub_model import StubLlm, _rate_limit_error, _server_error

MODEL_BACKEND_ENV = "MODEL_BACKEND"
MODEL_NAME_ENV = "MODEL_NAME"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MODEL_LOCATION = "global"
MODEL_BACKENDS = ("stub", "gemini")


def model_backend() -> str:
    value = os.environ.get(MODEL_BACKEND_ENV, "stub")
    if value not in MODEL_BACKENDS:
        raise ValueError(f"{MODEL_BACKEND_ENV} must be one of {MODEL_BACKENDS}: {value}")
    return value


USAGE_FILE_ENV = "MODEL_USAGE_FILE"  # one JSON line per real model response
MAX_REQUESTS_ENV = "MODEL_MAX_REQUESTS"  # stop calling the real model after this many


class FaultableGemini(Gemini):
    """A real Gemini model with the same model fault point as the stub, a record of the
    token usage, and a cap on the number of requests across processes (cost guard)."""

    owner: str = ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        try:
            await faults.ainject(faults.POINT_MODEL, target=self.owner or None)
        except faults.InjectedRateLimit as exc:
            raise _rate_limit_error(str(exc)) from exc
        except faults.InjectedFault as exc:
            raise _server_error(str(exc)) from exc
        usage = os.environ.get(USAGE_FILE_ENV)
        limit = int(os.environ.get(MAX_REQUESTS_ENV, "0"))
        if usage:
            path = Path(usage)
            sent = path.read_text().count('"request"') if path.exists() else 0
            if limit and sent >= limit:
                raise RuntimeError(f"{MAX_REQUESTS_ENV}={limit} reached")
            with path.open("a") as f:
                f.write(json.dumps({"request": self.owner}) + "\n")
        async for response in super().generate_content_async(llm_request, stream):
            meta = response.usage_metadata
            if usage and meta:
                row = {
                    "input": meta.prompt_token_count or 0,
                    "output": (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0),
                }
                with Path(usage).open("a") as f:
                    f.write(json.dumps(row) + "\n")
            yield response


def build_model(stub: StubLlm) -> BaseLlm:
    """Return `stub` for MODEL_BACKEND=stub (default), otherwise a Gemini model."""
    if model_backend() == "stub":
        return stub
    return FaultableGemini(
        owner=stub.owner,
        model=os.environ.get(MODEL_NAME_ENV, DEFAULT_MODEL),
        client_kwargs={
            "enterprise": True,
            "location": os.environ.get("MODEL_LOCATION", DEFAULT_MODEL_LOCATION),
        },
    )
