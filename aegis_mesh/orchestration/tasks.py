"""A run owns its state and telemetry. No mutable global execution context."""

import os
import hmac
from aegis_mesh.risk.operational import load_profile
from typing import TypedDict, Protocol
from langgraph.graph import StateGraph, START, END
from langgraph.errors import GraphRecursionError

from aegis_mesh.core.config import get_settings
from aegis_mesh.governance.gate import before_execution
from aegis_mesh.database.audit import journal
from aegis_mesh.core.events import Run, traced
from aegis_mesh.core.observability import track_execution
from aegis_mesh.schemas.tasks import (
    Action,
    Assignment,
    Input,
    Task,
    Response,
    Observation,
    Plan,
    Halt,
)
from aegis_mesh.tools.registry import REGISTRY, authorize, encode, execute
from aegis_mesh.verification.checks import verify


class State(TypedDict, total=False):
    plan: list[Assignment]
    memory: list[Observation]
    action: Action
    output: object
    method: str


class Gateway(Protocol):
    def plan(self, task: Input, meta: dict) -> Plan: ...
    def choose(
        self, task: Input, assignment: Assignment, memory: list[Observation], meta: dict
    ) -> Action: ...


def source(task, state):
    if state["action"].source == "input":
        return task.document
    if not state["memory"]:
        raise Halt("no_previous_result")
    value = state["memory"][-1].result
    return value if isinstance(value, str) else encode(value)


def build(task, run, limit, gateway, policy):
    profile = load_profile() if policy is None else None
    key = os.getenv("MESH_GROUP_KEY", "")
    if key and len(key) < 32:
        raise Halt("policy_unavailable")
    group = (
        hmac.digest(key.encode(), task.document.encode(), "sha256").hex()
        if key
        else None
    )

    def supervisor(state, meta):
        if gateway is None:
            if not isinstance(task, Task):
                raise Halt("missing_actions")
            plan = []
            for action in task.actions:
                if action.tool not in REGISTRY:
                    raise Halt("permission_denied")
                plan.append(
                    Assignment(
                        agent=REGISTRY[action.tool].role, instruction=action.tool
                    )
                )
        else:
            run.calls += 1
            plan = gateway.plan(task, meta).steps
        if not 1 <= len(plan) <= 3 or 1 + 3 * len(plan) > limit:
            raise Halt("step_limit")
        return {"plan": plan}

    def route(state):
        index = len(state["memory"])
        return END if index == len(state["plan"]) else state["plan"][index].agent

    def worker(state, meta):
        i = len(state["memory"])
        assignment = state["plan"][i]
        if gateway is not None:
            run.calls += 1
            action = gateway.choose(task, assignment, state["memory"], meta)
        else:
            action = task.actions[i]
        authorize(assignment.agent, action)
        meta["tool"] = action.tool
        return {"action": action}

    def call(state, meta):
        action = state["action"]
        role = route(state)
        authorize(role, action)
        text = source(task, state)
        meta.update(tool=action.tool, input_chars=len(text), role=role)
        if profile:
            meta.update(profile.decide(meta))
            method = meta["check"]
        else:
            method = policy(dict(meta)) if policy else "replay"
        if group:
            meta["task_group"] = group
        if method not in {"schema", "replay", "independent"}:
            raise Halt("policy_unavailable")
        meta["check"] = method
        with before_execution(
            run.execution_id, role, action, meta, getattr(task, "require_review", False)
        ):
            output = execute(role, action, text)
        return {"output": output, "method": meta["check"]}

    def check(state, meta):
        role = route(state)
        action = state["action"]
        meta.update(tool=action.tool, check=state["method"])
        verify(role, action, source(task, state), state["output"], state["method"])
        obs = Observation(
            agent=role,
            tool=action.tool,
            source=action.source,
            result=state["output"],
            check=state["method"],
        )
        return {"memory": [*state["memory"], obs]}

    graph = StateGraph(State)
    roles = sorted({v.role for v in REGISTRY.values()})
    for name, fn in [
        ("supervisor", supervisor),
        ("invoke_tool", call),
        ("verify", check),
    ]:
        graph.add_node(name, traced(run, name, fn))
    for role in roles:
        graph.add_node(role, traced(run, role, worker))
        graph.add_edge(role, "invoke_tool")
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", route, roles)
    graph.add_edge("invoke_tool", "verify")
    graph.add_conditional_edges("verify", route, [*roles, END])
    return graph.compile()


def run_task(
    task: Input, *, gateway: Gateway | None = None, sink=None, policy=None
) -> Response:
    limit = get_settings().max_workflow_steps
    with track_execution() as execution_id, journal(execution_id, sink) as save:
        run = Run(execution_id, save)
        try:
            result = build(task, run, limit, gateway, policy).invoke(
                {"memory": []}, config={"recursion_limit": limit + 1}
            )
        except GraphRecursionError as exc:
            raise Halt("step_limit") from exc
        return Response(
            execution_id=execution_id,
            observations=result["memory"],
            steps=len(run.events),
            model_calls=run.calls,
        )
