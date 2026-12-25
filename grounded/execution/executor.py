"""Translate one validated action into one mechanical execution result."""

import asyncio
from datetime import timedelta
from time import monotonic

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from grounded.browser import BrowserSession, SessionProvider, TargetResolver
from grounded.errors import (
    ActionContractError,
    ErrorCategory,
    SessionUnavailableError,
    UnsupportedActionError,
)
from grounded.execution.actions import SUPPORTED_ACTIONS, perform, require_actionable
from grounded.interfaces import ArtifactSink
from grounded.models import (
    ActionResult,
    ActionType,
    AgentAction,
    ArtifactRef,
    ExecutionScope,
    WaitParameters,
)
from grounded.models.base import utc_now
from grounded.models.execution import ActionExecutionStatus

# A safety bound for APIs without a timeout parameter, including raw keyboard
# dispatch and download saving. Timeout-aware Playwright calls use session defaults.
_OPERATION_LIMIT_SECONDS = 300


class BrowserActionExecutor:
    """Execute on the initial page of the session owned by a trusted scope."""

    def __init__(
        self,
        *,
        scope: ExecutionScope,
        sessions: SessionProvider,
        targets: TargetResolver,
        artifacts: ArtifactSink,
    ) -> None:
        self._scope = scope
        self._sessions = sessions
        self._targets = targets
        self._artifacts = artifacts

    async def execute(self, action: AgentAction, *, attempt: int = 1) -> ActionResult:
        if type(attempt) is not int or attempt < 1:
            raise ValueError("attempt must be a positive integer")

        started = utc_now()
        timer = monotonic()
        status = ActionExecutionStatus.SUCCEEDED
        category: ErrorCategory | None = None
        error: str | None = None
        evidence: list[ArtifactRef] = []
        session: BrowserSession | None = None
        dispatch_started = False
        limit: float = _OPERATION_LIMIT_SECONDS
        if isinstance(action.parameters, WaitParameters):
            limit = action.parameters.timeout_ms / 1000

        try:
            async with asyncio.timeout(limit):
                if action.action_type not in SUPPORTED_ACTIONS:
                    raise UnsupportedActionError("Action type is unsupported")
                session = await self._sessions.get_session(self._scope)
                if session.session_id != self._scope.session_id or not session.usable:
                    raise SessionUnavailableError("Session is unavailable")
                locator = None
                if action.target is not None:
                    resolved = await self._targets.resolve(
                        session,
                        action.target,
                        observation_id=action.observation_id,
                        require_present=action.action_type is not ActionType.WAIT,
                    )
                    locator = resolved.locator
                    await require_actionable(action, locator)

                dispatch_started = True
                artifact = await perform(action, session, locator, self._scope, self._artifacts)
                if artifact is not None:
                    evidence.append(artifact)
        except ActionContractError as exc:
            status = ActionExecutionStatus.FAILED
            if not dispatch_started:
                category = exc.category
                error = "Browser action refused"
            else:
                error = "Browser action failed after dispatch began"
        except (PlaywrightTimeoutError, TimeoutError):
            status = ActionExecutionStatus.TIMED_OUT
            error = "Browser action timed out"
        except (PlaywrightError, OSError) as exc:
            status = ActionExecutionStatus.FAILED
            error = "Browser action could not complete"
            if isinstance(exc, PlaywrightError) and not dispatch_started:
                # Only target checks reach Playwright before dispatch, so the target is at
                # fault (a malformed selector, for example) unless the session was lost.
                usable = session is not None and session.usable
                category = (
                    ErrorCategory.INVALID_TARGET if usable else ErrorCategory.SESSION_UNAVAILABLE
                )
                error = "Browser action refused"

        return ActionResult(
            action_id=action.action_id,
            execution_id=self._scope.owner.execution_id,
            attempt=attempt,
            status=status,
            started_at=started,
            finished_at=started + timedelta(seconds=monotonic() - timer),
            error=error,
            error_category=category,
            evidence=evidence,
        )
