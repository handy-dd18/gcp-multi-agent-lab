"""Model selection shared by all roles (design 5)."""

from __future__ import annotations

import os

from google.adk.models import BaseLlm, Gemini

from .stub_model import StubLlm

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


def build_model(stub: StubLlm) -> BaseLlm:
    """Return `stub` for MODEL_BACKEND=stub (default), otherwise a Gemini model."""
    if model_backend() == "stub":
        return stub
    return Gemini(
        model=os.environ.get(MODEL_NAME_ENV, DEFAULT_MODEL),
        client_kwargs={
            "enterprise": True,
            "location": os.environ.get("MODEL_LOCATION", DEFAULT_MODEL_LOCATION),
        },
    )
