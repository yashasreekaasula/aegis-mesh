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
