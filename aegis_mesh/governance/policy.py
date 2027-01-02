"""Constrained policy documents. Scores are rule points, never probabilities."""

from typing import Literal, Annotated
from pydantic import Field, model_validator
from aegis_mesh.schemas.tasks import Strict

Name = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,62}$")]
Mode = Literal["observe", "supervise", "enforce"]


class Contract(Strict):
    kind: Literal["exact", "absolute", "grounding"]
    version: Literal[1] = 1
    tolerance: float = Field(default=0, ge=0, le=1e12, allow_inf_nan=False)

    @model_validator(mode="after")
    def consistent(self):
        if self.tolerance and self.kind != "absolute":
            raise ValueError("tolerance is specific to numeric checks")
        return self


class Rule(Strict):
    contract: Contract | None = None
    access: Literal["allow", "review", "deny"] = "review"
    mode: Mode | None = None
    sensitivity: int = Field(default=0, ge=0, le=70)
    reviewers: Literal[1, 2] = 1
    verification: Literal["none", "human", "independent"] = "none"


class Policy(Strict):
    mode: Mode = "observe"
    review_at: int = Field(default=60, ge=1, le=100)
    hourly_calls: int = Field(default=1000, ge=1, le=100000)
    operations: dict[Name, Rule] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_modes(self):
        levels = ["observe", "supervise", "enforce"]
        for rule in self.operations.values():
            if rule.contract and (
                rule.verification != "independent"
                or (rule.mode or self.mode) == "enforce"
            ):
                raise ValueError("comparisons require an independent external check")
            if (rule.mode or self.mode) == "enforce" and rule.verification == "human":
                raise ValueError("gateway only supports independent verification")
            if rule.mode and levels.index(rule.mode) < levels.index(self.mode):
                raise ValueError("operation cannot weaken the agent mode")
        return self


def evaluate(policy, operation, history, suspended=False):
    allowed = operation in policy.operations
    rule = policy.operations.get(operation, Rule(access="deny"))
    mode = rule.mode or policy.mode
    reasons = []
    points = {
        "sensitivity": rule.sensitivity,
        "recent_failures": min(20, 5 * history["failures"]),
        "recent_denials": min(10, 5 * history["denials"]),
    }
    score = sum(points.values())
    if not allowed:
        reasons.append("unregistered_operation")
    elif rule.access == "deny":
        reasons.append("prohibited")
    if history["calls"] >= policy.hourly_calls:
        reasons.append("hourly_limit")
    deny = bool(reasons)
    if rule.access == "review" or rule.reviewers == 2:
        reasons.append("mandatory_review")
    if score >= policy.review_at:
        reasons.append("risk_threshold")
    effect = "deny" if deny else "review" if reasons else "allow"
    if suspended:
        reasons.append("agent_suspended")
        effect = "deny"
    return dict(
        mode=mode,
        effect=effect,
        reasons=reasons,
        points=points,
        score=score,
        required=rule.reviewers,
        verification=rule.verification,
        contract=rule.contract.model_dump() if rule.contract else None,
        state="denied"
        if suspended
        else "observing"
        if mode == "observe"
        else {"allow": "authorized", "deny": "denied", "review": "pending"}[effect],
    )
