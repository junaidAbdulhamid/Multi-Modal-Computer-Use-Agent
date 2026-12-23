"""Execution contracts: action results and the execution state machine.

``ActionResult`` records only what the executor did. It never states that an
outcome or task succeeded; that is the verifier's job.

State machine
-------------
Legal transitions (``TRANSITIONS``)::

    PENDING    -> OBSERVING
    OBSERVING  -> PLANNING, RECOVERING
    PLANNING   -> OBSERVING, EXECUTING, RECOVERING
    EXECUTING  -> VERIFYING, RECOVERING
    VERIFYING  -> OBSERVING, COMPLETED, RECOVERING
    RECOVERING -> OBSERVING, PLANNING

Every nonterminal state may also move to FAILED or CANCELLED. COMPLETED,
FAILED and CANCELLED are terminal and have no outgoing transitions.

Task-completion evidence is NOT enforced here. The future orchestration and
verification layers must ensure COMPLETED is only requested with sufficient
task-level evidence.
"""

from __future__ import annotations

from datetime import UTC
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from grounded.errors import ErrorCategory
from grounded.models.base import (
    Frozen,
    FrozenList,
    GroundedModel,
    NonBlankStr,
    UTCDatetime,
    new_id,
    utc_now,
)
from grounded.models.observation import ArtifactRef


class ActionExecutionStatus(StrEnum):
    """Mechanical result of executing an action (not an outcome verdict)."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class ActionResult(GroundedModel):
    """What an executor did for one action attempt."""

    action_id: UUID
    execution_id: UUID | None = None
    attempt: StrictInt = Field(default=1, ge=1)
    status: ActionExecutionStatus
    started_at: UTCDatetime
    finished_at: UTCDatetime
    error: NonBlankStr | None = None
    # Set only for refusals made before anything was dispatched.
    error_category: ErrorCategory | None = None
    evidence: Frozen[list[ArtifactRef]] = Field(default_factory=FrozenList)

    @model_validator(mode="after")
    def _check_result(self) -> Self:
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not precede started_at")
        if self.status is not ActionExecutionStatus.SUCCEEDED and self.error is None:
            raise ValueError("a non-succeeded result requires an error message")
        if self.error_category is not None and self.status is not ActionExecutionStatus.FAILED:
            raise ValueError("error_category is only valid on a failed result")
        return self


class ExecutionStatus(StrEnum):
    """Execution lifecycle states."""

    PENDING = "pending"
    OBSERVING = "observing"
    PLANNING = "planning"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES: frozenset[ExecutionStatus] = frozenset(
    {ExecutionStatus.COMPLETED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}
)

_S = ExecutionStatus

_ACTIVE_TRANSITIONS: dict[ExecutionStatus, frozenset[ExecutionStatus]] = {
    _S.PENDING: frozenset({_S.OBSERVING}),
    _S.OBSERVING: frozenset({_S.PLANNING, _S.RECOVERING}),
    _S.PLANNING: frozenset({_S.OBSERVING, _S.EXECUTING, _S.RECOVERING}),
    _S.EXECUTING: frozenset({_S.VERIFYING, _S.RECOVERING}),
    _S.VERIFYING: frozenset({_S.OBSERVING, _S.COMPLETED, _S.RECOVERING}),
    _S.RECOVERING: frozenset({_S.OBSERVING, _S.PLANNING}),
}

TRANSITIONS: dict[ExecutionStatus, frozenset[ExecutionStatus]] = {
    **{
        status: targets | {_S.FAILED, _S.CANCELLED}
        for status, targets in _ACTIVE_TRANSITIONS.items()
    },
    _S.COMPLETED: frozenset(),
    _S.FAILED: frozenset(),
    _S.CANCELLED: frozenset(),
}


# Bound on recorded transitions. Once one slot remains, only a terminal transition is
# allowed, so every execution can always be ended. EXECUTING is refused earlier, so an
# executed action can always still be verified.
MAX_HISTORY = 1_000


class InvalidTransitionError(ValueError):
    """Raised when a state transition is not legal."""


class StateTransition(GroundedModel):
    """One recorded state change."""

    from_status: ExecutionStatus
    to_status: ExecutionStatus
    at: UTCDatetime
    reason: str | None = None


class ExecutionState(GroundedModel):
    """Immutable execution state. Change state only via ``transition``."""

    execution_id: UUID = Field(default_factory=new_id)
    task_id: UUID
    status: ExecutionStatus = ExecutionStatus.PENDING
    created_at: UTCDatetime = Field(default_factory=utc_now)
    updated_at: UTCDatetime = Field(default_factory=utc_now)
    history: tuple[StateTransition, ...] = ()

    @model_validator(mode="after")
    def _check_history(self) -> Self:
        """Replay history so state cannot be constructed or copied into an illegal one."""
        if len(self.history) > MAX_HISTORY:
            raise ValueError(f"history exceeds {MAX_HISTORY} transitions")
        current = ExecutionStatus.PENDING
        previous_at = self.created_at
        for step in self.history:
            if step.from_status is not current:
                raise ValueError("history is not a contiguous chain from PENDING")
            if step.to_status not in TRANSITIONS[step.from_status]:
                raise ValueError(
                    f"history contains illegal transition "
                    f"{step.from_status.value} -> {step.to_status.value}"
                )
            if step.at < previous_at:
                raise ValueError("history timestamps must not go backwards")
            current, previous_at = step.to_status, step.at
        if self.status is not current:
            raise ValueError("status does not match history")
        if self.updated_at < self.created_at or (self.history and self.updated_at != previous_at):
            raise ValueError("updated_at is inconsistent with history")
        return self

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def can_transition(self, target: ExecutionStatus) -> bool:
        return target in TRANSITIONS[self.status]

    def transition(
        self,
        target: ExecutionStatus,
        *,
        reason: str | None = None,
        at: UTCDatetime | None = None,
    ) -> ExecutionState:
        """Return a new state moved to ``target`` or raise ``InvalidTransitionError``."""
        if not self.can_transition(target):
            raise InvalidTransitionError(
                f"illegal transition {self.status.value} -> {target.value}"
            )
        if len(self.history) + 1 >= MAX_HISTORY and target not in TERMINAL_STATUSES:
            raise InvalidTransitionError(
                "history limit reached: only COMPLETED, FAILED or CANCELLED are allowed"
            )
        if target is ExecutionStatus.EXECUTING and len(self.history) + 2 >= MAX_HISTORY:
            raise InvalidTransitionError("history limit: no room to verify after executing")
        # A clock that stepped backwards must not block FAILED or CANCELLED.
        moment = at if at is not None else max(utc_now(), self.updated_at)
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise InvalidTransitionError("transition time must be timezone-aware")
        try:
            moment = moment.astimezone(UTC)
        except OverflowError as exc:
            raise InvalidTransitionError("transition time is out of range") from exc
        if moment < self.updated_at:
            raise InvalidTransitionError("transition time precedes the previous update")
        record = StateTransition(
            from_status=self.status, to_status=target, at=moment, reason=reason
        )
        return ExecutionState(
            execution_id=self.execution_id,
            task_id=self.task_id,
            status=target,
            created_at=self.created_at,
            updated_at=moment,
            history=(*self.history, record),
        )
