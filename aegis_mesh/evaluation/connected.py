"""Opt-in cohort export of verified v2 observations. No names, payloads or raw IDs."""

from collections import Counter
import hashlib
import hmac
import json

FEATURES = ("sensitivity", "is_child", "required_reviewers")
SCHEMA = "aegis-trace.reference-disagreement.v1"


def dataset(org, rows, families, secret):
    def mask(namespace, value):
        message = f"{SCHEMA}/{org}/{namespace}/{value}".encode()
        return hmac.digest(secret.encode(), message, "sha256").hex()

    excluded = Counter()
    samples = []
    for r in rows:
        d = r["decision"]
        if r["state"] != "succeeded":
            excluded["not_completed_successfully"] += 1
            continue
        if r["verification"] not in {"PASSED", "FAILED"}:
            excluded["unresolved"] += 1
            continue
        if r["mode"] == "enforce":
            source = "gateway"
        elif r["evidence"] and d.get("contract"):
            c = d["contract"]
            source = f"{c['kind']}.v{c['version']}"
        else:
            excluded["no_comparison_contract"] += 1
            continue
        family = mask("family", families[r["trace"].hex])
        bucket = int(family[:8], 16) % 10
        context = dict(
            sensitivity=d["points"]["sensitivity"],
            is_child=int(r["parent"] is not None),
            required_reviewers=d["required"],
        )
        samples.append(
            dict(
                sample=mask("id", r["id"]),
                group=family,
                trace=mask("trace", r["trace"]),
                partition="train"
                if bucket < 7
                else "validation"
                if bucket == 7
                else "test",
                source=source,
                agent=mask("agent", r["agent"]),
                operation=mask("operation", r["operation"]),
                revision=r["revision"],
                context=context,
                failed=int(r["verification"] == "FAILED"),
            )
        )
    result = dict(
        schema=SCHEMA,
        features=list(FEATURES),
        selected_traces=len(families),
        excluded=dict(excluded),
        samples=samples,
    )
    result["checksum"] = hashlib.sha256(
        json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return result
