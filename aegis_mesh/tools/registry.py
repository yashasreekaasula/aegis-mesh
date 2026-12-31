"""Pure, bounded operations on caller-provided data. No file, network or shell tools."""

import json
from importlib.util import find_spec
from aegis_mesh.tools.retrieval import retrieve
from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType

from pydantic import Field, ValidationError
from aegis_mesh.schemas.tasks import Action, Halt, Role, Strict


class Empty(Strict):
    pass


class Query(Strict):
    query: str = Field(min_length=1, max_length=120)


class Key(Strict):
    key: str = Field(min_length=1, max_length=120)


def parse(text):
    def reject(_):
        raise ValueError

    def distinct(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    return json.loads(text, parse_constant=reject, object_pairs_hook=distinct)


def extract(text, key):
    obj = parse(text)
    if not isinstance(obj, dict) or key not in obj:
        raise ValueError
    return obj[key]


def stats(text):
    values = parse(text)
    if not isinstance(values, list) or not 1 <= len(values) <= 1000:
        raise ValueError
    if any(type(n) is not int or abs(n) > 10**12 for n in values):
        raise ValueError
    return dict(
        count=len(values), total=sum(values), minimum=min(values), maximum=max(values)
    )


def search(text, query):
    return [
        {"line": i, "text": s}
        for i, s in enumerate(text.splitlines(), 1)
        if query.casefold() in s.casefold()
    ][:8]


def count(text):
    return {
        "characters": len(text),
        "words": len(text.split()),
        "lines": len(text.splitlines()),
    }


@dataclass(frozen=True)
class Tool:
    role: Role
    description: str
    args: type[Strict]
    call: Callable


REGISTRY = MappingProxyType(
    {
        **(
            {
                "retrieve_passages": Tool(
                    "research",
                    "Rank document passages by sparse word overlap and return exact start and end offsets",
                    Query,
                    retrieve,
                )
            }
            if find_spec("qdrant_client")
            else {}
        ),
        "find_lines": Tool(
            "research",
            "Return first 8 lines containing query, case insensitive",
            Query,
            search,
        ),
        "text_stats": Tool(
            "analysis",
            "Count Unicode characters, words and lines of text",
            Empty,
            count,
        ),
        "integer_stats": Tool(
            "analysis",
            "Count, total, min and max of JSON list of integers",
            Empty,
            stats,
        ),
        "json_field": Tool(
            "execution", "Select one top-level field from a JSON object", Key, extract
        ),
    }
)


def authorize(role, action):
    tool = REGISTRY.get(action.tool)
    if tool is None or role != tool.role:
        raise Halt("permission_denied")
    return tool


def execute(role: Role, action: Action, text: str):
    tool = authorize(role, action)
    try:
        args = tool.args.model_validate(action.arguments)
        result = tool.call(text, **args.model_dump())
        if len(encode(result)) > 4096:
            raise Halt("output_limit")
        return result
    except (
        ValidationError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise Halt("invalid_tool_input") from exc


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
