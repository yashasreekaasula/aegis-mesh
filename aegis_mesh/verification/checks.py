"""Operational checks only. Replay cannot prove real-world factual accuracy."""

import json
from aegis_mesh.schemas.tasks import Halt
from aegis_mesh.tools.registry import authorize, encode, execute


def verify(role, action, text, result, method):
    authorize(role, action)
    if method == "replay":
        valid = encode(execute(role, action, text)) == encode(result)
    elif method == "independent":
        if action.tool == "integer_stats":
            seq = sorted(json.loads(text))
            check = {
                "count": len(seq),
                "total": sum(reversed(seq)),
                "minimum": seq[0],
                "maximum": seq[-1],
            }
        elif action.tool == "retrieve_passages":
            from aegis_mesh.tools.retrieval import validate_evidence

            if not validate_evidence(text, action.arguments["query"], result):
                raise Halt("verification_failed")
            return
        elif action.tool == "find_lines":
            lines = text.splitlines()
            q = action.arguments["query"].strip().casefold()
            positions = [i for i, x in enumerate(lines) if q in x.casefold()][:8]
            check = [{"text": lines[i], "line": i + 1} for i in positions]
        elif action.tool == "json_field":
            check = json.loads(text)[action.arguments["key"].strip()]
        elif action.tool == "text_stats":
            import re

            check = {
                "words": len(re.findall(r"\S+", text)),
                "characters": sum(1 for _ in text),
                "lines": len(text.splitlines()),
            }
        else:
            raise Halt("verifier_missing")
        valid = encode(check) == encode(result)
    elif method == "schema":
        # Only available for explicitly selected research baselines.
        valid = len(encode(result)) <= 4096
    else:
        raise Halt("verifier_missing")
    if not valid:
        raise Halt("verification_failed")
