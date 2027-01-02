"""Workspace-scoped control plane. Tenant and runtime identity always come from the key."""

import hashlib
import os
import secrets
import time
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID, uuid4
import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import Field

from aegis_mesh.database.audit import connect
from aegis_mesh.governance.access import window
from aegis_mesh.governance.policy import Name, Policy, evaluate
from aegis_mesh.schemas.tasks import Strict, Halt

LOCAL = UUID(int=1)
Label = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9 ._-]*$")
]


class Private(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def call(request):
            if request.method == "POST":
                n = request.headers.get("content-length", "")
                if (
                    "transfer-encoding" in request.headers
                    or not n.isascii()
                    or not n.isdigit()
                    or len(n) > 8
                    or int(n) > 65536
                ):
                    raise HTTPException(413, "bounded_body_required")
            try:
                response = await handler(request)
                response.headers["Cache-Control"] = "no-store"
                return response
            except RequestValidationError as exc:
                raise HTTPException(422, "invalid_request") from exc
            except psycopg.IntegrityError as exc:
                raise HTTPException(409, "record_conflict") from exc
            except (psycopg.Error, Halt) as exc:
                raise HTTPException(503, "control_plane_unavailable") from exc

        return call


router = APIRouter(prefix="/api/v2", route_class=Private, tags=["Connected agents"])


@dataclass
class Session:
    db: psycopg.Connection
    org: UUID
    actor: str
    role: str
    agent: UUID | None = None

    def require(self, *roles):
        if self.role not in roles:
            raise HTTPException(403, "wrong_role")

    def event(self, action, subject):
        self.db.execute(
            "INSERT INTO fleet_events(org,actor,action,subject) VALUES(%s,%s,%s,%s)",
            (self.org, self.actor, action, subject),
        )

    def get_agent(self, identifier):
        row = self.db.execute(
            """SELECT a.*,p.rules FROM connected_agents a JOIN policy_versions p
            ON (p.org,p.agent,p.revision)=(a.org,a.id,a.revision)
            WHERE a.org=%s AND a.id=%s FOR UPDATE OF a""",
            (self.org, identifier),
        ).fetchone()
        if not row:
            raise HTTPException(404, "agent_not_found")
        return row

    def assess(self, a, operation, policy=None):
        history = self.db.execute(
            """SELECT count(*) calls,
            count(*) FILTER (WHERE state='failed' OR verification='FAILED') failures,
            count(*) FILTER (WHERE state='denied') denials FROM spans
            WHERE org=%s AND agent=%s AND started_at>now()-interval '1 hour'""",
            (self.org, a["id"]),
        ).fetchone()
        return evaluate(
            policy or Policy.model_validate(a["rules"]),
            operation,
            history,
            a["suspended"],
        )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session(request: Request):
    auth = request.headers.getlist("authorization")
    if (
        len(auth) != 1
        or not auth[0].startswith("Bearer ")
        or not 39 <= len(auth[0]) <= 300
    ):
        raise HTTPException(401, "authentication_required")
    token = auth[0][7:]
    admin = os.getenv("MESH_OPERATOR_TOKEN", "")
    audit = os.getenv("MESH_AUDITOR_TOKEN", "")
    legacy = os.getenv("MESH_AGENT_TOKEN", "")
    if len(admin) < 32 or admin in {audit, legacy} or (audit and audit == legacy):
        raise HTTPException(503, "invalid_configuration")
    with connect() as db, db.transaction():
        if secrets.compare_digest(token.encode(), admin.encode()):
            s = Session(db, LOCAL, "operator", "admin")
        elif audit and secrets.compare_digest(token.encode(), audit.encode()):
            s = Session(db, LOCAL, "auditor", "auditor")
        else:
            row = db.execute(
                "SELECT org,id,role,agent FROM principals WHERE digest=%s AND NOT revoked FOR SHARE",
                (digest(token),),
            ).fetchone()
            if not row:
                raise HTTPException(401, "invalid_credential")
            s = Session(db, row["org"], str(row["id"]), row["role"], row["agent"])
        window.check(("v2", s.actor), 360, time.monotonic())
        yield s


Auth = Annotated[Session, Depends(session, scope="function")]


def issue(s, label, role, agent=None):
    token = "agm_" + secrets.token_urlsafe(36)
    identifier = uuid4()
    s.db.execute(
        """INSERT INTO principals(org,id,label,role,agent,digest) VALUES(%s,%s,%s,%s,%s,%s)""",
        (s.org, identifier, label, role, agent, digest(token)),
    )
    s.event("issue_" + role, identifier)
    return dict(id=identifier, token=token, org=s.org, agent=agent, role=role)


class Organization(Strict):
    name: Label
    administrator: Label


@router.post("/organizations")
def organization(body: Organization, s: Auth):
    if s.actor != "operator":
        raise HTTPException(403, "bootstrap_only")
    org = uuid4()
    s.db.execute("INSERT INTO organizations(org,name) VALUES(%s,%s)", (org, body.name))
    s.event("create_workspace", org)
    return issue(Session(s.db, org, s.actor, "admin"), body.administrator, "admin")


class Member(Strict):
    label: Label
    role: Literal["reviewer", "auditor", "admin", "verifier"]


@router.post("/members")
def member(body: Member, s: Auth):
    s.require("admin")
    return issue(s, body.label, body.role)


@router.post("/keys/{key}/{action}")
def key_change(key: UUID, action: Literal["rotate", "revoke"], s: Auth):
    s.require("admin")
    if str(key) == s.actor:
        raise HTTPException(409, "use_another_administrator")
    row = s.db.execute(
        """UPDATE principals SET revoked=true WHERE org=%s AND id=%s AND NOT revoked
        RETURNING label,agent,role""",
        (s.org, key),
    ).fetchone()
    if not row:
        raise HTTPException(404, "unknown_key")
    s.event("revoke", key)
    if action == "rotate":
        return issue(s, **row)
    return {"revoked": True}


class Registration(Strict):
    name: Name
    framework: Name = "python"
    policy: Policy


@router.post("/agents")
def register(body: Registration, s: Auth):
    s.require("admin")
    identifier = uuid4()
    s.db.execute(
        "INSERT INTO connected_agents(org,id,name,framework) VALUES(%s,%s,%s,%s)",
        (s.org, identifier, body.name, body.framework),
    )
    s.db.execute(
        "INSERT INTO policy_versions(org,agent,revision,rules) VALUES(%s,%s,1,%s)",
        (s.org, identifier, Jsonb(body.policy.model_dump())),
    )
    s.event("register", identifier)
    return issue(s, body.name, "agent", identifier)


class Pulse(Strict):
    version: Label


@router.post("/heartbeat")
def heartbeat(body: Pulse, s: Auth):
    s.require("agent")
    a = s.get_agent(s.agent)
    s.db.execute(
        "UPDATE connected_agents SET last_seen=now(),version=%s WHERE org=%s AND id=%s",
        (body.version, s.org, s.agent),
    )
    if a["version"] != body.version:
        s.event("version_" + body.version, s.agent)
    return {k: a[k] for k in ("id", "name", "revision", "suspended", "rules")}


class Preview(Strict):
    operation: Name
    policy: Policy | None = None


@router.post("/agents/{agent}/simulate")
def simulate(agent: UUID, body: Preview, s: Auth):
    s.require("admin", "reviewer", "auditor")
    return s.assess(s.get_agent(agent), body.operation, body.policy)


class Change(Strict):
    expected_revision: int = Field(ge=1)
    policy: Policy


def invalidate(s, agent):
    s.db.execute(
        """UPDATE spans SET state='cancelled',ended_at=now() WHERE org=%s AND agent=%s
             AND state IN ('authorized','pending')""",
        (s.org, agent),
    )


@router.post("/agents/{agent}/policy")
def update_policy(agent: UUID, body: Change, s: Auth):
    s.require("admin")
    a = s.get_agent(agent)
    if a["revision"] != body.expected_revision:
        raise HTTPException(409, "stale_revision")
    revision = a["revision"] + 1
    s.db.execute(
        "INSERT INTO policy_versions(org,agent,revision,rules) VALUES(%s,%s,%s,%s)",
        (s.org, agent, revision, Jsonb(body.policy.model_dump())),
    )
    s.db.execute(
        "UPDATE connected_agents SET revision=%s WHERE org=%s AND id=%s",
        (revision, s.org, agent),
    )
    invalidate(s, agent)
    s.event("policy_v" + str(revision), agent)
    return {"revision": revision}


@router.get("/agents/{agent}/policies")
def history(agent: UUID, s: Auth):
    s.require("admin", "reviewer", "auditor")
    return s.db.execute(
        "SELECT revision,rules,created_at FROM policy_versions WHERE org=%s AND agent=%s ORDER BY revision DESC LIMIT 100",
        (s.org, agent),
    ).fetchall()


@router.post("/agents/{agent}/{command}")
def suspend(agent: UUID, command: Literal["suspend", "resume"], s: Auth):
    s.require("admin")
    s.get_agent(agent)
    s.db.execute(
        "UPDATE connected_agents SET suspended=%s WHERE org=%s AND id=%s",
        (command == "suspend", s.org, agent),
    )
    if command == "suspend":
        invalidate(s, agent)
    s.event(command, agent)
    return {"suspended": command == "suspend"}


@router.get("/fleet")
def snapshot(s: Auth):
    s.require("admin", "reviewer", "auditor", "verifier")

    def rows(query):
        return s.db.execute(query, (s.org,)).fetchall()

    agents = rows("""SELECT a.*,p.rules,coalesce(a.last_seen>now()-interval '90 seconds',false) AS online
        FROM connected_agents a JOIN policy_versions p ON (p.org,p.agent,p.revision)=(a.org,a.id,a.revision)
        WHERE a.org=%s ORDER BY name""")
    # Hide binding digests even from reviewers. Expired decisions never authorize a claim.
    spans = rows("""SELECT id,agent,operation,trace,parent,version,revision,decision,mode,
        CASE WHEN state IN ('pending','authorized') AND expires_at<=now() THEN 'expired' ELSE state END AS state,
        started_at,expires_at,claimed_at,ended_at,outcome,verification,evidence,
        COALESCE((SELECT jsonb_agg(jsonb_build_object('actor',v.actor,'decision',v.decision,
        'at',v.at,'reason',v.reason) ORDER BY v.at) FROM review_votes v
        WHERE v.org=spans.org AND v.span=spans.id),'[]'::jsonb) AS votes
        FROM spans WHERE org=%s ORDER BY (state='pending' AND expires_at>now()) DESC, started_at DESC LIMIT 200""")
    return dict(
        spans=spans,
        workspace=rows("SELECT name,org FROM organizations WHERE org=%s")[0],
        role=s.role,
        local=s.actor in {"operator", "auditor"},
        actor=s.actor,
        agents=agents,
        keys=rows(
            "SELECT id,label,role,agent,revoked,created_at FROM principals WHERE org=%s ORDER BY created_at DESC"
        )
        if s.role == "admin"
        else [],
        events=rows(
            "SELECT * FROM fleet_events WHERE org=%s ORDER BY seq DESC LIMIT 100"
        ),
    )


@router.get("/stream")
def stream(request: Request, s: Auth):
    """Reconnect periodically. Never retain a database transaction while streaming."""
    import asyncio
    from contextlib import contextmanager
    from fastapi.responses import StreamingResponse
    from fastapi.concurrency import run_in_threadpool
    from fastapi.encoders import jsonable_encoder
    import json

    s.require("admin", "reviewer", "auditor", "verifier")

    def read():
        with contextmanager(session)(request) as scoped:
            # Check credentials on each refresh, including after rotation.
            return json.dumps(jsonable_encoder(snapshot(scoped)), separators=(",", ":"))

    async def events():
        previous = None
        for _ in range(30):
            if await request.is_disconnected():
                return
            try:
                data = await run_in_threadpool(read)
            except (HTTPException, psycopg.Error, Halt):
                yield "event: unavailable\ndata: {}\n\n"
                return
            if data != previous:
                yield f"data: {data}\n\n"
            else:
                yield ": heartbeat\n\n"
            previous = data
            await asyncio.sleep(2)

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )
