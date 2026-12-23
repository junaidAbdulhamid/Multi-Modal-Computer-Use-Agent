"""Verification contracts.

Verification is separate from action execution: a successful action
(``ActionResult``) is never proof of a verified outcome. The assertion engine
that evaluates these contracts is not implemented in Module 1.1.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import Field, JsonValue, StrictBool, StrictInt, field_validator, model_validator

from grounded.models.base import (
    MAX_IDENT,
    Frozen,
    FrozenList,
    GroundedModel,
    NonBlankStr,
    UTCDatetime,
    new_id,
    reject_non_finite,
    utc_now,
)
from grounded.models.observation import ArtifactRef


class VerificationStatus(StrEnum):
    """Three-valued verification outcome."""

    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"


class AssertionType(StrEnum):
    """Typed assertion categories."""

    URL_MATCH = "url_match"
    ELEMENT_VISIBLE = "element_visible"
    ELEMENT_ABSENT = "element_absent"
    INPUT_VALUE = "input_value"
    DOWNLOADED_FILE = "downloaded_file"
    NETWORK_RESPONSE = "network_response"
    STATE_CHANGE = "state_change"
    VISUAL_MATCH = "visual_match"


def _is_empty(value: object) -> bool:
    """True for blank values, including containers that hold only blank values."""
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, dict):
        return all(_is_empty(item) for item in value.values())
    if isinstance(value, list):
        return all(_is_empty(item) for item in value)
    return value is None


class PostCondition(GroundedModel):
    """An expected outcome, defined before the action executes."""

    postcondition_id: UUID = Field(default_factory=new_id)
    assertion_type: AssertionType
    description: NonBlankStr = Field(max_length=MAX_IDENT)
    expected: Frozen[dict[str, JsonValue]] = Field(min_length=1, repr=False)
    required: StrictBool = True

    @field_validator("expected")
    @classmethod
    def _meaningful(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        """Reject expectations that assert nothing. Not a per-type schema check."""
        reject_non_finite(value)
        if any(not key.strip() for key in value):
            raise ValueError("expected keys must not be blank")
        if all(_is_empty(item) for item in value.values()):
            raise ValueError("expected needs at least one non-empty value")
        return value


class AssertionResult(GroundedModel):
    """The evaluated result of a single postcondition.

    ``required`` must mirror the postcondition. PASSED needs an observation or evidence.
    """

    postcondition_id: UUID
    status: VerificationStatus
    required: StrictBool = True
    message: str | None = None
    observation_id: UUID | None = None
    evidence: Frozen[list[ArtifactRef]] = Field(default_factory=FrozenList)
    evaluated_at: UTCDatetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def _passed_needs_evidence(self) -> Self:
        passed = self.status is VerificationStatus.PASSED
        if passed and self.observation_id is None and not self.evidence:
            raise ValueError("a passed assertion requires an observation_id or evidence")
        return self


class VerificationResult(GroundedModel):
    """Aggregated verification outcome for one action attempt.

    Only required assertions decide the status: PASSED needs at least one and all of
    them passed; any failed one makes it FAILED; otherwise it is INCONCLUSIVE.
    Optional assertions are recorded but do not affect the status.
    """

    verification_id: UUID = Field(default_factory=new_id)
    action_id: UUID
    execution_id: UUID | None = None
    attempt: StrictInt = Field(default=1, ge=1)
    status: VerificationStatus
    assertion_results: Frozen[list[AssertionResult]] = Field(default_factory=FrozenList)
    summary: str | None = None
    verified_at: UTCDatetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        statuses = {result.status for result in self.assertion_results if result.required}
        if VerificationStatus.FAILED in statuses:
            expected = VerificationStatus.FAILED
        elif statuses == {VerificationStatus.PASSED}:
            expected = VerificationStatus.PASSED
        else:
            expected = VerificationStatus.INCONCLUSIVE
        if self.status is not expected:
            raise ValueError(
                f"status {self.status.value} is inconsistent with assertion results "
                f"(expected {expected.value})"
            )
        return self
