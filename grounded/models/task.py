"""Task-level contracts.

``ExecutionConstraints`` are declarations only. This module does not enforce
them; enforcement belongs to future orchestration and authorization layers.
"""

from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, Field, JsonValue, StrictInt, field_validator

from grounded.models.base import (
    MAX_TEXT,
    FiniteFloat,
    Frozen,
    FrozenDict,
    FrozenList,
    GroundedModel,
    NonBlankStr,
    UTCDatetime,
    new_id,
    reject_non_finite,
    utc_now,
)

MAX_PARAMETERS_BYTES = 64 * 1024
MAX_ALLOWED_DOMAINS = 1_000

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN_RE = re.compile(rf"^(?:\*\.)?{_LABEL}(?:\.{_LABEL})*$")


def _validate_domain(value: str) -> str:
    """Accept a bare hostname (optionally ``*.`` prefixed). No scheme, port, path or bare ``*``."""
    domain = value.strip().lower()
    if len(domain) > 253 or not _DOMAIN_RE.fullmatch(domain):
        raise ValueError(f"invalid domain {value!r}: expected a hostname such as example.com")
    return domain


# Hostname pattern (ASCII/punycode). Wildcards only as a leading ``*.`` label.
Domain = Annotated[str, AfterValidator(_validate_domain)]


class EnvironmentType(StrEnum):
    """Kind of environment a task runs in. Browser comes first."""

    BROWSER = "browser"
    DESKTOP = "desktop"


class ExecutionMode(StrEnum):
    """How a task is executed."""

    EXPLORATORY = "exploratory"
    REPLAY = "replay"


class ExecutionConstraints(GroundedModel):
    """Declared execution bounds. Unset (None) means "no declared bound"."""

    max_steps: StrictInt | None = Field(default=None, gt=0)
    max_duration_seconds: FiniteFloat | None = Field(default=None, gt=0)
    max_retries: StrictInt | None = Field(default=None, ge=0)
    max_tokens: StrictInt | None = Field(default=None, gt=0)
    max_cost_usd: FiniteFloat | None = Field(default=None, ge=0)
    allowed_domains: Frozen[list[Domain]] = Field(
        default_factory=FrozenList, max_length=MAX_ALLOWED_DOMAINS
    )


class TaskRequest(GroundedModel):
    """A validated request for the agent to accomplish a goal."""

    task_id: UUID = Field(default_factory=new_id)
    goal: NonBlankStr = Field(max_length=MAX_TEXT)
    environment_type: EnvironmentType = EnvironmentType.BROWSER
    mode: ExecutionMode = ExecutionMode.EXPLORATORY
    constraints: ExecutionConstraints = Field(default_factory=ExecutionConstraints)
    parameters: Frozen[dict[str, JsonValue]] = Field(default_factory=FrozenDict, repr=False)
    created_at: UTCDatetime = Field(default_factory=utc_now)

    @field_validator("parameters")
    @classmethod
    def _finite_parameters(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        reject_non_finite(value)
        if len(json.dumps(value).encode()) > MAX_PARAMETERS_BYTES:
            raise ValueError(f"parameters exceed {MAX_PARAMETERS_BYTES} bytes")
        return value
