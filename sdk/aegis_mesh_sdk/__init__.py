"""AEGIS-MESH v2. No third-party runtime dependencies."""

import asyncio
import hashlib
import inspect
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from functools import wraps
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import urlsplit
from uuid import uuid4

_current = ContextVar("aegis_context", default=None)


class SupervisionError(RuntimeError):
    """No automatic retry. Reconcile an ambiguous result before reissuing it."""


def canonical(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def current_trace():
    """Return opaque trace metadata for propagation to another instrumented process."""
    context = _current.get()
    return {k: context[k] for k in ("trace", "id")} if context else None


def record_usage(*, tokens=None, cost_micros=None):
    """Set total tokens and millionths of a USD for the current call. Omit unknowns."""
    state = _current.get()
    if not state:
        raise RuntimeError("No active AEGIS call")
    for k, v in (("tokens", tokens), ("cost_micros", cost_micros)):
        if v is not None:
            if type(v) is not int or v < 0:
                raise ValueError(k)
            state["usage"][k] = v


class AegisClient:
    def __init__(
        self, url, token, *, version="1", timeout=5, passive=False, gateway_only=False
    ):
        endpoint = urlsplit(url)
        if (
            not endpoint.hostname
            or endpoint.username is not None
            or endpoint.password is not None
            or endpoint.path not in ("", "/")
            or endpoint.query
            or endpoint.fragment
            or (
                endpoint.scheme != "https"
                and not (
                    endpoint.scheme == "http"
                    and endpoint.hostname in {"127.0.0.1", "::1", "localhost"}
                )
            )
        ):
            raise ValueError("Use a private HTTPS origin or local loopback HTTP")
        if not token.startswith("agm_"):
            raise ValueError("An agent-scoped key is required")
        self._target = endpoint
        self._token = token
        self.version = version
        self.timeout = timeout
        self.passive = passive
        self.gateway_only = gateway_only
        self._queue = ThreadPoolExecutor(1, "aegis-events")
        self._slots = threading.BoundedSemaphore(256)
        self._stop = threading.Event()
        self._pulse = None
        self._lock = threading.Lock()
        self.dropped = 0

    @classmethod
    def from_env(cls):
        mode = os.getenv("AEGIS_MODE", "supervise")
        if mode not in {"observe", "supervise", "enforce"}:
            raise ValueError("Invalid AEGIS_MODE")
        return cls(
            os.getenv("AEGIS_URL", "http://127.0.0.1:8000"),
            os.environ["AEGIS_AGENT_TOKEN"],
            version=os.getenv("AEGIS_VERSION", "1"),
            passive=mode == "observe",
            gateway_only=mode == "enforce",
        )

    def _post(self, path, body):
        cls = HTTPSConnection if self._target.scheme == "https" else HTTPConnection
        conn = cls(self._target.hostname, self._target.port, timeout=self.timeout)
        try:
            conn.request(
                "POST",
                "/api/v2/" + path,
                canonical(body),
                {
                    "Authorization": "Bearer " + self._token,
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            if response.status != 200:
                raise SupervisionError(f"{path} returned HTTP {response.status}")
            return json.load(response)
        finally:
            conn.close()

    def heartbeat(self):
        return self._post("heartbeat", {"version": self.version})

    def _drop(self):
        with self._lock:
            self.dropped += 1

    def _enqueue(self, fn, *args):
        if not self._slots.acquire(blocking=False):
            self._drop()
            return

        def emit():
            try:
                fn(*args)
            except Exception:
                self._drop()
            finally:
                self._slots.release()

        try:
            self._queue.submit(emit)
        except RuntimeError:
            self._slots.release()
            self._drop()

    def __enter__(self):
        if self._pulse or self._stop.is_set():
            raise RuntimeError("Use a new client context")
        if not self.passive:
            self.heartbeat()
        else:
            self._enqueue(self.heartbeat)

        def loop():
            while not self._stop.wait(30):
                self._enqueue(self.heartbeat)

        self._pulse = threading.Thread(target=loop, daemon=True)
        self._pulse.start()
        return self

    def close(self):
        self._stop.set()
        if self._pulse:
            self._pulse.join()
        self._queue.shutdown(wait=True)

    def __exit__(self, *exc):
        self.close()

    def _new(self, name, payload, parent=None):
        parent = parent or current_trace()
        identifier = uuid4().hex
        binding = hashlib.sha256(
            canonical([identifier, name, payload]).encode()
        ).hexdigest()
        return dict(
            id=identifier,
            trace=parent["trace"] if parent else uuid4().hex,
            parent=parent["id"] if parent else None,
            binding=binding,
            operation=name,
        )

    def _begin(self, proposal, agent_name):
        if agent_name and self.heartbeat()["name"] != agent_name:
            raise SupervisionError("Agent name does not match credential")
        row = self._post("runs", dict(proposal, passive=self.passive))
        if self.passive and row["mode"] != "observe":
            raise SupervisionError("Passive reporting cannot enforce this policy")
        return row

    def _permit(self, proposal, agent_name, gateway=None):
        row = self._begin(proposal, agent_name)
        if (row["mode"] == "enforce") != (gateway is not None):
            raise SupervisionError("Use the configured execution boundary")
        if row["state"] == "observing":
            return
        endpoint = "runs/" + proposal["id"] + "/"
        deadline = time.monotonic() + 180
        while row["state"] in {"pending", "authorized"} and time.monotonic() < deadline:
            if gateway is None:
                row = self._post(endpoint + "claim", {"binding": proposal["binding"]})
                if row["state"] == "running":
                    return
            else:
                row = self._post(endpoint + "execute", gateway)
                if row["state"] == "succeeded" and row["verification"] == "PASSED":
                    return row["output"]
            if row["state"] == "pending":
                time.sleep(1)
        raise SupervisionError("No usable grant or verified result: " + row["state"])

    def execute(self, operation, document, *, arguments=None, parent=None):
        """Use the trusted gateway only. No local fallback or replay."""
        if self.passive:
            raise SupervisionError("A passive client cannot execute managed tools")
        payload = json.loads(
            canonical(dict(document=document, arguments=arguments or {}))
        )
        return self._permit(self._new(operation, payload, parent), None, payload)

    def _prepare(self, name, args, kwargs, parent):
        if self.passive:
            return self._new(name, None, parent), args, kwargs
        # Freeze the exact JSON arguments before waiting for approval.
        snapshot = json.loads(canonical([args, kwargs]))
        return self._new(name, snapshot, parent), snapshot[0], snapshot[1]

    def _finish(self, proposal, usage):
        self._post(
            "runs/" + proposal["id"] + "/finish",
            dict(binding=proposal["binding"], usage=usage),
        )

    def supervise(self, agent_name=None, *, operation=None, parent=None):
        """Wrap a function or coroutine. Shared tool boundaries can use the same decorator."""

        if self.gateway_only:
            raise SupervisionError("Enforce mode requires client.execute")

        def decorate(fn):
            name = operation or fn.__name__

            def prepare(args, kwargs):
                p, a, k = self._prepare(name, args, kwargs, parent)
                if self.passive:
                    self._enqueue(self._begin, p, agent_name)
                return p, a, k

            def enter(p):
                usage = {"success": False}
                token = _current.set(dict(trace=p["trace"], id=p["id"], usage=usage))
                return token, usage, time.perf_counter()

            def exit_call(p, token, usage, then):
                _current.reset(token)
                usage["milliseconds"] = (time.perf_counter() - then) * 1000
                if self.passive or not usage["success"]:
                    self._enqueue(self._finish, p, usage)
                    return False
                return True

            def report(p, usage):
                try:
                    self._finish(p, usage)
                except Exception as exc:
                    raise SupervisionError(
                        "Operation ran but reporting failed. Do not retry automatically."
                    ) from exc

            @wraps(fn)
            def sync(*args, **kwargs):
                p, a, k = prepare(args, kwargs)
                if not self.passive:
                    self._permit(p, agent_name)
                token, usage, then = enter(p)
                try:
                    result = fn(*a, **k)
                    usage["success"] = True
                    return result
                finally:
                    if exit_call(p, token, usage, then):
                        report(p, usage)

            @wraps(fn)
            async def asynchronous(*args, **kwargs):
                p, a, k = prepare(args, kwargs)
                if not self.passive:
                    await asyncio.to_thread(self._permit, p, agent_name)
                token, usage, then = enter(p)
                try:
                    result = await fn(*a, **k)
                    usage["success"] = True
                    return result
                finally:
                    if exit_call(p, token, usage, then):
                        await asyncio.to_thread(report, p, usage)

            return asynchronous if inspect.iscoroutinefunction(fn) else sync

        return decorate
