import asyncio
from contextlib import contextmanager
import json
import socket
from threading import Thread
import time

import pytest
import uvicorn
from langgraph.graph import START, END, StateGraph
from typing import TypedDict

from aegis_mesh.main import app
from sdk.aegis_mesh_sdk import (
    AegisClient,
    SupervisionError,
    current_trace,
    record_usage,
)
from tests.integration.test_fleet import fleet, new_org, enroll  # noqa: F401


@contextmanager
def server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        uv = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
        thread = Thread(target=uv.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if uv.started:
                    break
                time.sleep(0.02)
            assert uv.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            uv.should_exit = True
            thread.join(timeout=5)


def test_passive_failure_is_nonblocking(monkeypatch):
    with pytest.raises(ValueError):
        AegisClient("http://remote.invalid", "agm_test")

    def unavailable(*_):
        raise OSError

    client = AegisClient("http://localhost", "agm_test", passive=True)
    monkeypatch.setattr(client, "_post", unavailable)
    with client:
        opaque = object()
        assert client.supervise(operation="identity")(lambda v: v)(opaque) is opaque
    assert client.dropped == 3


@pytest.mark.usefixtures("fleet")
def test_real_server_and_graph(request):
    api = request.getfixturevalue("fleet")
    admin = new_org(api)
    registered = enroll(api, admin, "supervise", access="allow")
    child = enroll(api, admin, "supervise", access="allow")
    gateway = enroll(api, admin, "enforce", access="allow")
    passive = enroll(api, admin, "observe", access="deny")
    with server() as url:
        with (
            AegisClient(url, registered["token"]) as primary,
            AegisClient(url, child["token"]) as secondary,
        ):

            class State(TypedDict):
                text: str

            @secondary.supervise(operation="text_stats")
            async def node(state):
                assert current_trace()
                record_usage(tokens=17, cost_micros=240)
                return state

            graph = StateGraph(State)
            graph.add_node("run", node)
            graph.add_edge(START, "run")
            graph.add_edge("run", END)
            pipeline = graph.compile()

            @primary.supervise(operation="text_stats")
            async def invoke(state):
                return await pipeline.ainvoke(state)

            task = {"text": "private input"}
            assert asyncio.run(invoke(task)) == task
            assert current_trace() is None
            with pytest.raises(SupervisionError):
                primary.supervise(operation="unknown")(lambda: pytest.fail())()
        with AegisClient(url, gateway["token"]) as gate:
            assert gate.execute("text_stats", task["text"])["words"] == 2
        with AegisClient(url, passive["token"], passive=True) as watcher:
            assert watcher.supervise(operation="text_stats")(len)(task) == 1
        assert watcher.dropped == 0
    spans = api("fleet", key=admin)["spans"]
    assert task["text"] not in json.dumps(spans)
    sub = next(r for r in spans if r["agent"] == child["agent"])
    assert sub["outcome"]["tokens"] == 17
    assert any(r["id"] == sub["parent"] and r["trace"] == sub["trace"] for r in spans)
    assert (
        spans[0]["verification"] == "INCONCLUSIVE"
        and spans[0]["decision"]["effect"] == "deny"
    )


@pytest.mark.parametrize(
    ("kind", "value", "reference", "tolerance", "expected"),
    [
        ("exact", {"k": [1]}, {"k": [1]}, 0, "PASSED"),
        ("exact", True, 1, 0, "FAILED"),
        ("absolute", 3.1, 3, 0.1, "PASSED"),
        ("absolute", 3.10001, 3, 0.1, "FAILED"),
        ("absolute", True, 1, 0, "FAILED"),
        ("grounding", "a", "", 0, "INCONCLUSIVE"),
        ("grounding", "check", "precheck only", 0, "PASSED"),
        ("grounding", "missing", "text", 0, "FAILED"),
    ],
)
def test_bounded_verifier(kind, value, reference, tolerance, expected):
    from sdk.aegis_mesh_sdk.verifier import evaluate

    assert (
        evaluate(value, reference, dict(kind=kind, version=1, tolerance=tolerance))
        == expected
    )


def test_offline_comparison_and_limits(monkeypatch):
    import subprocess
    from sdk.aegis_mesh_sdk.verifier import evaluate

    def fail(*args, **kwargs):
        assert kwargs["env"] == {}
        raise subprocess.TimeoutExpired("comparison", 3)

    monkeypatch.setattr(subprocess, "run", fail)
    assert evaluate(1, 2, dict(kind="exact")) == "VERIFIER_UNAVAILABLE"
    with pytest.raises(ValueError):
        evaluate("x" * 65537, "", dict(kind="exact"))
    with pytest.raises(SupervisionError):
        AegisClient("http://localhost", "agm_test", gateway_only=True).supervise()


@pytest.mark.usefixtures("fleet")
def test_separate_evidence_adapter(request):
    from sdk.aegis_mesh_sdk.verifier import EvidenceClient

    api = request.getfixturevalue("fleet")
    admin = new_org(api)
    reg = enroll(
        api,
        admin,
        "supervise",
        access="allow",
        verification="independent",
        contract={"kind": "exact"},
    )
    verifier = api("members", dict(role="verifier", label="trusted"), admin)["token"]
    with server() as url:
        with AegisClient(url, reg["token"]) as client:
            fn = client.supervise(operation="text_stats")(len)
            assert fn("private input") == 13
        run = api("fleet", key=admin)["spans"][0]
        assert run["verification"] == "VERIFIER_UNAVAILABLE"
        path = "runs/" + run["id"]
        api(path + "/contract", {}, reg["token"], 403)
        api(path + "/verify", dict(result="PASSED", evidence="f" * 64), verifier, 409)
        # A new policy cannot silently change the verification of a prior call.
        api(
            "agents/" + reg["agent"] + "/policy",
            dict(
                expected_revision=1,
                policy=dict(operations={"text_stats": {"access": "deny"}}),
            ),
            admin,
        )
        receipt = EvidenceClient(url, verifier).compare(
            run["id"], observed=13, reference=14, source_id="local-only-check"
        )
        assert receipt["result"] == "FAILED" and receipt["job"]["revision"] == 1
        now = api("fleet", key=admin)
        assert now["spans"][0]["verification"] == "FAILED"
        assert "local-only-check" not in str(now)
        assert "private input" not in str(now)
        api(path + "/contract", {}, verifier, 409)
