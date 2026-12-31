"""Local-only smoke check using the host Python standard library."""

import json
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check():
    env = dict(
        line.split("=", 1)
        for line in (ROOT / "private/local.env").read_text().splitlines()
        if "=" in line
    )
    token = env["MESH_OPERATOR_TOKEN"]
    client = build_opener(ProxyHandler({}), LocalOnly())

    def api(route, payload=None):
        req = Request(
            "http://127.0.0.1:8000" + route,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
            },
        )
        with client.open(req, timeout=15) as resp:
            return json.load(resp)

    if api("/health/ready") != {"status": "ready"}:
        raise RuntimeError("API is not ready")
    with client.open("http://127.0.0.1:8000/", timeout=10) as resp:
        if b'id="root"' not in resp.read():
            raise RuntimeError("Dashboard is not ready")
    if "text_stats" in api("/api/v1/supervision")["protected"]:
        print("Console, supervision API and database ready. Skipped protected smoke task.")
        return
    doc = (ROOT / "pyproject.toml").read_text()
    result = api(
        "/api/v1/tasks",
        {
            "goal": "Count project configuration lines",
            "document": doc,
            "actions": [{"tool": "text_stats"}],
        },
    )
    if (
        result["observations"][0]["result"]["lines"] != len(doc.splitlines())
        or result["model_calls"] != 0
    ):
        raise RuntimeError("Unexpected task result")
    records = [
        r
        for r in api("/api/v1/supervision")["executions"]
        if r["execution_id"] == result["execution_id"]
    ]
    if (
        len(records) != 1
        or records[0]["status"] != "completed"
        or len(records[0]["trace"]) != 4
    ):
        raise RuntimeError("Expected the matching four-step trace")
    print("Console, API, LangGraph and PostgreSQL passed.", result["execution_id"])


if __name__ == "__main__":
    check()
