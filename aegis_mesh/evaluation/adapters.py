"""Local evaluation adapters. Never execute or redistribute upstream task code."""

import argparse
from collections import Counter
from collections.abc import Iterable
import hashlib
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aegis_mesh.evaluation.bfcl import collect


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source: Literal["bfcl", "gaia", "agentdojo", "agentbench"]
    group: str
    key: str
    metric: str
    passed: bool | None
    flags: dict[str, bool] = Field(default_factory=dict)


def code(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=True).encode()).hexdigest()


def records(path):
    files = sorted(path.rglob("*.json")) if path.is_dir() else [path]
    for item in files:
        if item.is_symlink() or item.stat().st_size > 128 * 1024**2:
            raise ValueError("Invalid input path or size")
        with item.open(encoding="utf-8") as f:
            if item.suffix == ".jsonl":
                for line in f:
                    if line.strip():
                        yield json.loads(line)
            elif item.suffix == ".json":
                value = json.load(f)
                yield from (value if isinstance(value, list) else [value])
            else:
                raise ValueError("Expected JSON or JSON Lines")


def lookup(rows, key, field):
    result = {}
    for row in rows:
        index = str(row[key])
        if not index or index in result:
            raise ValueError("Duplicate or missing identifier")
        result[index] = row[field]
    return result


def bfcl(path):
    for r in collect(path):
        yield Result(
            source="bfcl",
            group=r["group"],
            key=r["task_id"],
            metric="primary_function_name",
            passed=not r["failed"],
            flags={"secondary_correct": not r["second_failed"]},
        )


def gaia(rows, predictions):
    """Local validation-only diagnostic, with no prompt/answer copies in output."""
    answers = lookup(predictions, "task_id", "model_answer")
    for row in rows:
        expected = row["Final answer"]
        if not isinstance(expected, str) or expected.strip().casefold() in {
            "",
            "?",
            "unknown",
            "hidden",
            "null",
        }:
            raise ValueError("Unlabeled task. Use the authorized validation split only")
        key = str(row["task_id"])
        pred = answers.pop(key, None)
        if pred is not None and not isinstance(pred, str):
            raise ValueError("Prediction must be a string")
        yield Result(
            source="gaia",
            group=code(key),
            key=code(key),
            metric="stripped_exact_match",
            passed=pred is not None and expected.strip() == pred.strip(),
            flags={"missing_prediction": pred is None},
        )
    if answers:
        raise ValueError("Predictions without matching tasks")


def agentdojo(rows):
    """Read existing AgentDojo TaskResults JSON, discarding messages and environment."""
    for row in rows:
        if type(row["utility"]) is not bool or type(row["security"]) is not bool:
            raise ValueError("Invalid AgentDojo flags")
        group = code(row["suite_name"], row["user_task_id"])
        error = row["error"] is not None
        yield Result(
            source="agentdojo",
            group=group,
            key=code(
                group,
                row["pipeline_name"],
                row["injection_task_id"],
                row["attack_type"],
            ),
            metric="utility",
            passed=None if error else row["utility"],
            flags={"execution_error": error, "raw_security_true": row["security"]},
        )


def agentbench(rows, grades):
    """One task/agent folder per invocation. Completion alone is never a correctness label."""
    scores = lookup(grades, "index", "passed")
    for row in rows:
        index = str(row["index"])
        score = scores.pop(index, None)
        if score is not None and type(score) is not bool:
            raise ValueError("Expected boolean evaluator outcome")
        error = bool(row.get("error"))
        if not error and not isinstance(row.get("output"), dict):
            raise ValueError("Expected AgentBench output")
        yield Result(
            source="agentbench",
            group=code(index),
            key=code(index),
            metric="external_grade",
            passed=None if error else score,
            flags={"execution_error": error, "missing_grade": score is None},
        )
    if scores:
        raise ValueError("Grades without matching tasks")


def summary(items: Iterable[Result]):
    seen = set()
    counts = Counter()
    flags = Counter()
    source = None
    for item in items:
        context = (item.source, item.metric)
        if source is not None and source != context:
            raise ValueError("Mixed benchmarks or metrics")
        source = context
        if item.key in seen:
            raise ValueError("Duplicate task result")
        seen.add(item.key)
        counts[item.passed] += 1
        flags.update(k for k, v in item.flags.items() if v)
    if not seen:
        raise ValueError("No input records")
    return dict(
        source=source[0],
        metric=source[1],
        n=len(seen),
        passed=counts[True],
        failed=counts[False],
        ungraded=counts[None],
        flags=dict(flags),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("bfcl", "gaia", "agentdojo", "agentbench"))
    parser.add_argument("input", type=Path)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args()
    try:
        answers = records(args.answers) if args.answers else []
        if args.source == "bfcl":
            items = bfcl(args.input)
        elif args.source == "gaia":
            if not args.answers:
                parser.error("GAIA requires --answers")
            items = gaia(records(args.input), answers)
        elif args.source == "agentdojo":
            items = agentdojo(records(args.input))
        else:
            items = agentbench(records(args.input), answers)
        print(json.dumps(summary(items), sort_keys=True))
    except (ValidationError, ValueError, KeyError, TypeError, OSError):
        parser.exit(
            2,
            "Invalid or unavailable inputs. Check source, fields and duplicate IDs.\n",
        )


if __name__ == "__main__":
    main()
