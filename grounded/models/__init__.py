"""Validated, serializable domain contracts."""

from grounded.models.action import (
    ActionType,
    AgentAction,
    ElementTarget,
    ScrollDirection,
    ScrollParameters,
    SideEffectType,
    WaitCondition,
    WaitParameters,
    verification_coverage_errors,
)
from grounded.models.base import GroundedModel, safe_validation_errors
from grounded.models.execution import (
    MAX_HISTORY,
    TERMINAL_STATUSES,
    TRANSITIONS,
    ActionExecutionStatus,
    ActionResult,
    ExecutionState,
    ExecutionStatus,
    InvalidTransitionError,
    StateTransition,
)
from grounded.models.gate import is_verified, verification_errors
from grounded.models.observation import ArtifactRef, BoundingBox, Observation, UIElement
from grounded.models.session import ExecutionScope, SessionOwner, observation_lineage_errors
from grounded.models.task import (
    EnvironmentType,
    ExecutionConstraints,
    ExecutionMode,
    TaskRequest,
)
from grounded.models.verification import (
    AssertionResult,
    AssertionType,
    PostCondition,
    VerificationResult,
    VerificationStatus,
)

__all__ = [
    "MAX_HISTORY",
    "TERMINAL_STATUSES",
    "TRANSITIONS",
    "ActionExecutionStatus",
    "ActionResult",
    "ActionType",
    "AgentAction",
    "ArtifactRef",
    "AssertionResult",
    "AssertionType",
    "BoundingBox",
    "ElementTarget",
    "EnvironmentType",
    "ExecutionConstraints",
    "ExecutionMode",
    "ExecutionScope",
    "ExecutionState",
    "ExecutionStatus",
    "GroundedModel",
    "InvalidTransitionError",
    "Observation",
    "PostCondition",
    "ScrollDirection",
    "ScrollParameters",
    "SessionOwner",
    "SideEffectType",
    "StateTransition",
    "TaskRequest",
    "UIElement",
    "VerificationResult",
    "VerificationStatus",
    "WaitCondition",
    "WaitParameters",
    "is_verified",
    "observation_lineage_errors",
    "safe_validation_errors",
    "verification_coverage_errors",
    "verification_errors",
]
