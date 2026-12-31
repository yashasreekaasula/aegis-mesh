"""Per-task sparse retrieval with source offsets. No cross-request collection."""

from collections import Counter
from contextlib import closing
import math
import re

from aegis_mesh.schemas.tasks import Halt

WIDTH = 300
STRIDE = 250


def terms(text):
    return Counter(re.findall(r"\w+", text.casefold()))


def validate_evidence(text, query, rows):
    if not isinstance(rows, list) or len(rows) > 3:
        return False
    seen = set()
    for row in rows:
        start = row["start"]
        end = row["end"]
        if (
            type(start) is not int
            or type(end) is not int
            or start in seen
            or not 0 <= start < end <= len(text)
            or end != min(start + WIDTH, len(text))
            or start % STRIDE
            or row["passage"] != text[start:end]
            or not (terms(query).keys() & terms(row["passage"]).keys())
        ):
            return False
        seen.add(start)
    return bool(rows)


def retrieve(text, query):
    from qdrant_client import QdrantClient, models

    vocabulary = {}

    def vector(content):
        counts = terms(content)
        if not counts:
            return None
        norm = math.sqrt(sum(n * n for n in counts.values()))
        entries = sorted(
            (vocabulary.setdefault(w, len(vocabulary)), n / norm)
            for w, n in counts.items()
        )
        return models.SparseVector(
            indices=[k for k, _ in entries], values=[v for _, v in entries]
        )

    target = vector(query)
    points = []
    for start in range(0, len(text), STRIDE):
        values = vector(text[start : start + WIDTH])
        if values:
            points.append(models.PointStruct(id=start, vector={"words": values}))
        if start + WIDTH >= len(text):
            break
    if not points or target is None:
        raise Halt("missing_evidence")
    with closing(QdrantClient(":memory:")) as client:
        client.create_collection(
            collection_name="evidence",
            vectors_config={},
            sparse_vectors_config={"words": models.SparseVectorParams()},
        )
        client.upsert(collection_name="evidence", points=points)
        matches = client.query_points(
            collection_name="evidence",
            query=target,
            using="words",
            with_payload=False,
            limit=len(points),
        ).points
    hits = sorted(
        (hit for hit in matches if hit.score > 0), key=lambda hit: (-hit.score, hit.id)
    )
    rows = [
        {
            "start": p.id,
            "end": min(p.id + WIDTH, len(text)),
            "passage": text[p.id : p.id + WIDTH],
        }
        for p in hits[:3]
    ]
    if not validate_evidence(text, query, rows):
        raise Halt("missing_evidence")
    return rows
