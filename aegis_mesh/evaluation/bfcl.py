"""Read-only BFCL V4 multiple-choice tool selection. No benchmark code is executed."""

from __future__ import annotations
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

WHEEL_SHA = "8555bc9407a56682ceb7d969e87eb724f6b679deb0ef05114d9c6e786406b103"
FEATURES = ("query_terms", "candidates", "best_overlap", "margin", "ties", "name_terms")


def words(text):
    return set(
        re.findall(r"[^\W_]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).casefold())
    )


def propose(question, tools):
    """Cheap name-only overlap. Stable ties follow input order."""
    query = words(question)
    names = [words(t["name"]) for t in tools]
    scores = [len(query & n) / max(1, len(query | n)) for n in names]
    order = sorted(range(len(tools)), key=lambda i: -scores[i])
    first = order[0]
    best = scores[first]
    features = dict(
        zip(
            FEATURES,
            (
                len(query),
                len(names),
                best,
                best - scores[order[1]],
                scores.count(best),
                len(names[first]),
            ),
            strict=True,
        )
    )
    return tools[first]["name"], features


def second_opinion(question, tools):
    """Independent selection using names and descriptions, with local IDF weights."""
    query = words(question)
    docs = [words(t["name"] + " " + t.get("description", "")) for t in tools]
    counts = Counter(word for d in docs for word in d)

    def score(i):
        t = tools[i]
        matches = sorted(query & docs[i])
        return sum(
            (1 + math.log((len(tools) + 1) / (1 + counts[w]))) for w in matches
        ) / math.sqrt(max(1, len(docs[i]))) + 0.5 * len(query & words(t["name"]))

    return tools[max(range(len(tools)), key=score)]["name"]


def cases(wheel):
    path = Path(wheel)
    if hashlib.sha256(path.read_bytes()).hexdigest() != WHEEL_SHA:
        raise ValueError("Use the untouched bfcl-eval==2025.12.17 wheel")
    with ZipFile(path) as z:
        for split in ("live_multiple", "multiple"):
            name = f"BFCL_v4_{split}.json"

            def read(prefix, filename=name):
                return [
                    json.loads(line)
                    for line in z.read(
                        "bfcl_eval/data/" + prefix + filename
                    ).splitlines()
                ]

            answers = {a["id"]: a["ground_truth"] for a in read("possible_answer/")}
            tasks = read("")
            if len(answers) != len(tasks):
                raise ValueError("Inconsistent source")
            for row in tasks:
                tools = row["function"]
                question = "\n".join(
                    m["content"] for m in row["question"][0] if m["role"] == "user"
                )
                truth = answers[row["id"]]
                if (
                    not question
                    or len(tools) < 2
                    or len(truth) != 1
                    or len(truth[0]) != 1
                ):
                    raise ValueError(f"Unexpected task shape: {row['id']}")
                yield split, row["id"], question, tools, next(iter(truth[0]))


def collect(wheel):
    """Group transitive overlaps in exact normalized questions or candidate names."""
    records = []
    parents = {}

    def find(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    seen = {}
    for split, key, q, tools, truth in cases(wheel):
        parents[key] = key
        signatures = ["q:" + " ".join(q.casefold().split())] + [
            "t:" + t["name"].casefold() for t in tools
        ]
        for sig in signatures:
            other = seen.setdefault(sig, key)
            parents[find(key)] = find(other)
        prediction, features = propose(q, tools)
        alternative = second_opinion(q, tools)
        records.append(
            dict(
                task_id=key,
                partition=split,
                **features,
                failed=int(prediction != truth),
                second_failed=int(alternative != truth),
            )
        )
    for row in records:
        row["group"] = find(row["task_id"])
    return records
