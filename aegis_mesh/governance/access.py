"""Local single-instance access policy. Identity never comes from the model or task."""

import os
from collections import defaultdict, deque
from secrets import compare_digest
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request


class Window:
    """Bounded role buckets. Use an external shared limiter before scaling workers."""

    def __init__(self):
        self.lock = Lock()
        self.times = defaultdict(deque)

    def check(self, key, limit, now):
        with self.lock:
            q = self.times[key]
            while q and q[0] <= now - 60:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    429,
                    "rate_limited",
                    headers={"Retry-After": str(int(60 - (now - q[0])) + 1)},
                )
            q.append(now)


window = Window()


def authorize_http(request: Request):
    token = os.getenv("MESH_OPERATOR_TOKEN", "")
    auditor = os.getenv("MESH_AUDITOR_TOKEN", "")
    if len(token) < 32 or (auditor and (len(auditor) < 32 or auditor == token)):
        raise HTTPException(503, "operator_not_configured")
    agent = os.getenv("MESH_AGENT_TOKEN", "")
    if agent and (len(agent) < 32 or agent in {token, auditor}):
        raise HTTPException(503, "ambiguous_credentials")
    headers = request.headers.getlist("authorization")
    presented = headers[0].encode() if len(headers) == 1 else b""
    if compare_digest(presented, ("Bearer " + token).encode()):
        role = "operator"
    elif auditor and compare_digest(presented, ("Bearer " + auditor).encode()):
        role = "auditor"
    elif agent and compare_digest(presented, ("Bearer " + agent).encode()):
        role = "agent"
    else:
        raise HTTPException(
            401, "authentication_required", headers={"WWW-Authenticate": "Bearer"}
        )
    agent_endpoint = request.scope["route"].path.startswith("/api/v1/agent/")
    if agent_endpoint != (role == "agent"):
        raise HTTPException(403, "wrong_role")
    request.state.identity = role
    if agent_endpoint and request.scope["route"].path.endswith("/claim"):
        window.check(("agent", "claim"), 240, monotonic())
    write = request.method != "GET"
    if role == "auditor" and write:
        raise HTTPException(403, "read_only")
    if request.scope["route"].path.startswith("/api/v1/reviews/"):
        window.check(("operator", "reviews"), 60, monotonic())
    elif not (agent_endpoint and request.scope["route"].path.endswith("/claim")):
        window.check((role, write), 30 if write else 120, monotonic())
    if write:
        size = request.headers.get("content-length", "")
        if (
            "transfer-encoding" in request.headers
            or not size.isdecimal()
            or len(size) > 10
        ):
            raise HTTPException(411, "content_length_required")
        if int(size) > 65536:
            raise HTTPException(413, "request_too_large")
