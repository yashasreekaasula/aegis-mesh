"""Public contracts and bounded task-local messages."""

from typing import Literal
from pydantic import UUID4, BaseModel, ConfigDict, Field, JsonValue

Role = Literal["research", "analysis", "execution"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Action(Strict):
    tool: str = Field(pattern=r"^[a-z_]{1,40}$")
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=8)
    source: Literal["input", "previous"] = "input"


class Assignment(Strict):
    agent: Role
    instruction: str = Field(min_length=1, max_length=240)


class Plan(Strict):
    steps: list[Assignment] = Field(min_length=1, max_length=3)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    goal: str = Field(min_length=1, max_length=500, pattern=r"\S")
    document: str = Field(min_length=1, max_length=12000)


class Task(Input):
    require_review: bool = False
    actions: list[Action] = Field(min_length=1, max_length=3)


class Observation(BaseModel):
    agent: Role
    tool: str
    source: Literal["input", "previous"]
    result: JsonValue
    check: Literal["replay", "independent", "schema"]


class Response(BaseModel):
    execution_id: UUID4
    observations: list[Observation] = Field(min_length=1)
    steps: int
    model_calls: int


class Halt(Exception):
    """Only fixed internal codes may cross the API boundary."""
