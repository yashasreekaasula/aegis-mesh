"""Fixed comparisons in a short-lived process. No external modules or user programs."""

import json
import sys
from decimal import Decimal, localcontext


def compare(document):
    observed, reference, rule = document
    kind = rule["kind"]
    if kind == "exact":

        def encode(value):
            return json.dumps(
                value, sort_keys=True, allow_nan=False, separators=(",", ":")
            )

        return encode(observed) == encode(reference)
    if kind == "absolute":
        if type(reference) not in (int, float):
            return None
        if type(observed) not in (int, float):
            return False
        with localcontext() as ctx:
            ctx.prec = 5000
            return abs(Decimal(str(observed)) - Decimal(str(reference))) <= Decimal(
                str(rule["tolerance"])
            )
    if kind == "grounding":
        if not isinstance(reference, str) or not reference.strip():
            return None
        return (
            isinstance(observed, str)
            and bool(observed.strip())
            and observed in reference
        )
    return None


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
        resource.setrlimit(resource.RLIMIT_AS, (128 * 1024**2, 128 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    answer = compare(json.loads(sys.stdin.buffer.read(65537)))
    print({None: "INCONCLUSIVE", False: "FAILED", True: "PASSED"}[answer])
