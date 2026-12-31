"""Runtime policy for operational failures. The BFCL selector cannot be loaded here."""

from __future__ import annotations
import math
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from aegis_mesh.schemas.tasks import Halt
from aegis_mesh.tools.registry import REGISTRY

TARGET = "tool_or_check_error_v1"
FEATURES = ("prior_steps", "prior_calls", "log_input_chars", *sorted(REGISTRY))


def vector(row):
    """Allowlist excludes post-decision events, status, duration, and identifiers."""
    if row["tool"] not in REGISTRY:
        raise ValueError("unseen tool")
    return [
        row["prior_steps"],
        row["prior_calls"],
        math.log1p(row["input_chars"]),
        *(int(row["tool"] == key) for key in sorted(REGISTRY)),
    ]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    target: Literal["tool_or_check_error_v1"]
    version: str = Field(pattern="^[a-zA-Z0-9_.-]{1,48}$")
    features: list[str]
    mean: list[float]
    scale: list[float]
    coefficients: list[float]
    intercept: float
    threshold: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def check_schema(self):
        if tuple(self.features) != FEATURES or any(
            len(arr) != len(FEATURES)
            for arr in [self.mean, self.scale, self.coefficients]
        ):
            raise ValueError("incompatible schema")
        if any(v < 1e-12 for v in self.scale):
            raise ValueError("invalid scale")
        return self

    def decide(self, row):
        contributions = {
            key: (x - center) / scale * weight
            for key, x, center, scale, weight in zip(
                FEATURES,
                vector(row),
                self.mean,
                self.scale,
                self.coefficients,
                strict=True,
            )
        }
        log_odds = self.intercept + sum(contributions.values())
        if not math.isfinite(log_odds):
            raise Halt("policy_unavailable")
        score = 1 / (1 + math.exp(-max(-40, min(40, log_odds))))
        return dict(
            risk=score,
            model_version=self.version,
            threshold=self.threshold,
            log_odds_terms=contributions,
            intercept=self.intercept,
            check="independent" if score >= self.threshold else "replay",
        )


def load_profile():
    path = os.getenv("MESH_RISK_PROFILE")
    if path is None:
        return None
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError("oversized")
        return Profile.model_validate_json(data)
    except (OSError, ValueError, ValidationError) as exc:
        raise Halt("policy_unavailable") from exc
