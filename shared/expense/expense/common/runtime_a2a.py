"""A role as a managed A2aAgent for Agent Runtime (T-19, U-7; ADR-0011).

Agent Runtime documents A2A only for the `A2aAgent` template, not for a custom container.
`runtime_a2a_agent(role)` wraps the same ADK agent that `server.main` serves locally, so the
three roles differ only in `AGENT_ROLE`. The builders are module-level functions with plain
keyword arguments: the SDK pickles the agent for the deploy and calls them again in the runtime.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.runners import Runner

from . import call_trace, faults
from .a2a_support import ROLES, build_role_agent

STREAMING = True


def _install_faults() -> None:
    """Experiments only: a runtime has no fault file, so FAULT_JSON carries its contents."""
    if payload := os.environ.get("FAULT_JSON"):
        path = Path(tempfile.gettempdir()) / "faults.json"
        path.write_text(payload, encoding="utf-8")
        os.environ[faults.FAULT_FILE_ENV] = str(path)


def build_executor(role: str) -> Any:
    """`agent_executor_builder` of A2aAgent: ADK's executor over a Runner of the role's agent."""
    _install_faults()

    from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
    from google.adk.a2a.executor.config import A2aAgentExecutorConfig

    from .a2a_support import TRUST_CALLER_USER_ID_ENV, trusting_request_converter
    from .state import build_memory_service, build_session_service

    runner = Runner(
        app_name=role,
        agent=build_role_agent(role),
        session_service=build_session_service(),
        memory_service=build_memory_service(),
    )
    config = None
    if os.environ.get(TRUST_CALLER_USER_ID_ENV, "").lower() == "true":
        config = A2aAgentExecutorConfig(request_converter=trusting_request_converter)
    if call_trace.enabled():  # experiments only
        inner = (config or A2aAgentExecutorConfig()).request_converter

        def traced(request: Any, part_converter: Any) -> Any:
            call_trace.mark("execute", role=role)
            return inner(request, part_converter)

        config = A2aAgentExecutorConfig(request_converter=traced)
        call_trace.mark("executor_ready", role=role)
    return A2aAgentExecutor(runner=runner, config=config)


def _card(role: str, agent: BaseAgent) -> Any:
    from a2a.types import AgentSkill
    from vertexai.agent_engines.templates.a2a import create_agent_card

    skill = AgentSkill(id=role, name=role, description=agent.description or role, tags=["expense"])
    return create_agent_card(
        agent_name=role,
        description=agent.description or role,
        skills=[skill],
        streaming=STREAMING,
    )


def runtime_a2a_agent(role: str) -> Any:
    """The `A2aAgent` to pass to `client.runtimes.create(agent=...)`."""
    from vertexai.agent_engines.templates.a2a import A2aAgent

    from .state import build_task_store

    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}: {role}")
    return A2aAgent(
        agent_card=_card(role, build_role_agent(role)),
        agent_executor_builder=build_executor,
        agent_executor_kwargs={"role": role},
        task_store_builder=build_task_store,  # TASK_STORE=memory|sqlite|sql, as for server.main
    )
