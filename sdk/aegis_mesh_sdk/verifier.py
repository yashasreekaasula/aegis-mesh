"""Trusted client-side evidence adapter. This module never calls the action."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

from . import AegisClient, canonical, SupervisionError


def evaluate(observed, reference, rule):
    raw = canonical([observed, reference, rule]).encode()
    if len(raw) > 65536:
        raise ValueError("Evidence exceeds the 64 KiB comparison limit")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(Path(__file__).with_name("_compare.py"))],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
            timeout=3,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "VERIFIER_UNAVAILABLE"
    verdict = result.stdout.decode().strip()
    if verdict not in {"PASSED", "FAILED", "INCONCLUSIVE"}:
        return "VERIFIER_UNAVAILABLE"
    return verdict


class EvidenceClient:
    """Use a separate verifier process with independently sourced inputs."""

    def __init__(self, url, token):
        self._client = AegisClient(url, token)

    @classmethod
    def from_env(cls):
        return cls(
            os.getenv("AEGIS_URL", "http://127.0.0.1:8000"),
            os.environ["AEGIS_VERIFIER_TOKEN"],
        )

    def compare(self, run_id, *, observed, reference, source_id):
        if not isinstance(source_id, str) or not 1 <= len(source_id.strip()) <= 256:
            raise ValueError("Supply a local source reference")
        path = "runs/" + str(UUID(str(run_id)))
        job = self._client._post(path + "/contract", {})
        rule = job["contract"]
        if rule["version"] != 1 or rule["kind"] not in {
            "exact",
            "absolute",
            "grounding",
        }:
            raise SupervisionError("Unsupported contract")
        result = evaluate(observed, reference, rule)
        # The local caller must retain the evidence and source identifier for audit.
        proof = hashlib.sha256(
            canonical([job, observed, reference, source_id, result]).encode()
        ).hexdigest()
        receipt = dict(result=result, evidence=proof, contract=rule)
        self._client._post(path + "/verify", receipt)
        return dict(receipt, job=job)
