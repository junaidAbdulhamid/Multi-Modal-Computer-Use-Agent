"""Shared error categories for session access and action execution.

A category on an error (or on ``ActionResult.error_category``) guarantees that
nothing was dispatched to the environment. Failures that may have had an effect
must not use these types. Messages must not contain action values, URLs or secrets.
"""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar


class ErrorCategory(StrEnum):
    """Why an action was refused before dispatch."""

    UNAUTHORIZED_SESSION = "unauthorized_session"
    SESSION_UNAVAILABLE = "session_unavailable"
    INVALID_TARGET = "invalid_target"
    UNSUPPORTED_ACTION = "unsupported_action"


class ActionContractError(RuntimeError):
    """Base for categorized refusals."""

    category: ClassVar[ErrorCategory]


class UnauthorizedSessionError(ActionContractError):
    """No live ownership record matches the scope. Includes unknown and released sessions."""

    category = ErrorCategory.UNAUTHORIZED_SESSION


class SessionUnavailableError(ActionContractError):
    """The scope owns the session, but it cannot currently be used."""

    category = ErrorCategory.SESSION_UNAVAILABLE


class InvalidTargetError(ActionContractError):
    """The target cannot be resolved safely or cannot take the action."""

    category = ErrorCategory.INVALID_TARGET


class TargetNotFoundError(InvalidTargetError):
    """No element matches the target."""


class AmbiguousTargetError(InvalidTargetError):
    """More than one element matches the target."""


class UnsupportedActionError(ActionContractError):
    """The executor does not implement this action."""

    category = ErrorCategory.UNSUPPORTED_ACTION
