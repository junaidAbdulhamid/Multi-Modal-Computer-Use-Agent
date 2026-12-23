import asyncio
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from playwright.async_api import BrowserContext, Error, Locator, Page
from pydantic import ValidationError

from grounded.actions import BrowserActionExecutor
from grounded.browser import BrowserSession
from grounded.errors import ErrorCategory
from grounded.interfaces import ActionExecutor, AttemptAwareExecutor
from grounded.models import (
    ActionType,
    AgentAction,
    AssertionType,
    ElementTarget,
    ExecutionScope,
    PostCondition,
    SessionOwner,
)
from grounded.models.execution import ActionExecutionStatus
from tests.fakes.artifact_sink import FakeArtifactSink
from tests.fakes.session_provider import FakeSessionProvider
from tests.fakes.target_resolver import FakeTargetResolver

TARGET = ElementTarget(selector="#submit")


def action(kind: ActionType = ActionType.CLICK, **fields: object) -> AgentAction:
    return AgentAction.model_validate(
        {
            "action_type": kind,
            "observation_id": uuid4(),
            "postconditions": [
                PostCondition(
                    assertion_type=AssertionType.STATE_CHANGE,
                    description="Business state is confirmed independently",
                    expected={"state": "approved"},
                )
            ],
            **fields,
        }
    )


@pytest.fixture
def setup() -> tuple[
    BrowserActionExecutor,
    BrowserSession,
    FakeSessionProvider,
    FakeTargetResolver,
    MagicMock,
    ExecutionScope,
]:
    page = MagicMock(spec=Page)
    page.is_closed.return_value = False
    locator = MagicMock(spec=Locator)
    locator.count.return_value = 1
    locator.is_visible.return_value = True
    locator.is_enabled.return_value = True
    page.locator.return_value = locator
    session = BrowserSession(context=MagicMock(spec=BrowserContext), page=page)
    provider = FakeSessionProvider()
    owner = SessionOwner(tenant_id=uuid4(), task_id=uuid4(), execution_id=uuid4())
    scope = provider.register(owner, session)
    targets = FakeTargetResolver({TARGET: "#submit"})
    executor = BrowserActionExecutor(
        scope=scope, sessions=provider, targets=targets, artifacts=FakeArtifactSink()
    )
    return executor, session, provider, targets, locator, scope


@pytest.mark.parametrize(
    ("kind", "fields"),
    [
        (ActionType.CLICK, {}),
        (ActionType.NAVIGATE, {"value": "file:///tmp/fixture.html"}),
        (ActionType.TYPE, {"target": TARGET}),
        (ActionType.SELECT, {"target": TARGET, "value": ""}),
        (ActionType.SCROLL, {"parameters": {"direction": "down", "amount_px": 0}}),
        (ActionType.KEYBOARD_PRESS, {"value": "bad key"}),
        (ActionType.WAIT, {"parameters": {"condition": "element_visible"}}),
        (ActionType.DOWNLOAD, {"target": TARGET, "value": "path"}),
    ],
)
def test_malformed_actions_refused_by_frozen_model(
    kind: ActionType, fields: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        action(kind, **fields)


async def test_mechanical_success_and_lineage(setup) -> None:
    executor, session, _, resolver, locator, scope = setup
    assert isinstance(executor, ActionExecutor)
    assert isinstance(executor, AttemptAwareExecutor)
    proposal = action(target=TARGET)
    result = await executor.execute(proposal, attempt=3)
    assert result.status is ActionExecutionStatus.SUCCEEDED
    assert result.action_id == proposal.action_id
    assert result.execution_id == scope.owner.execution_id
    assert result.attempt == 3
    assert result.finished_at >= result.started_at
    assert result.error is result.error_category is None
    assert result.evidence == []
    assert resolver.calls == [(session.session_id, TARGET, proposal.observation_id)]
    locator.click.assert_awaited_once_with(button="left")


async def test_provider_is_checked_again_after_release(setup) -> None:
    executor, session, provider, resolver, locator, _ = setup
    proposal = action(target=TARGET)
    await executor.execute(proposal)
    provider.release(session.session_id)
    result = await executor.execute(proposal)
    assert result.status is ActionExecutionStatus.FAILED
    assert result.error_category is ErrorCategory.UNAUTHORIZED_SESSION
    assert len(resolver.calls) == 1
    locator.click.assert_awaited_once()


async def test_closed_session_is_refused(setup) -> None:
    executor, session, _, resolver, locator, _ = setup
    await session.close()
    result = await executor.execute(action(target=TARGET))
    assert result.status is ActionExecutionStatus.FAILED
    assert result.error_category is ErrorCategory.SESSION_UNAVAILABLE
    assert resolver.calls == []
    locator.click.assert_not_awaited()


@pytest.mark.parametrize("check", ["missing", "ambiguous", "hidden", "disabled"])
async def test_target_refusals_are_categorized_without_dispatch(setup, check: str) -> None:
    executor, _, _, _, locator, _ = setup
    if check in {"missing", "ambiguous"}:
        locator.count.return_value = 0 if check == "missing" else 2
    elif check == "hidden":
        locator.is_visible.return_value = False
    else:
        locator.is_enabled.return_value = False
    result = await executor.execute(action(target=TARGET))
    assert result.status is ActionExecutionStatus.FAILED
    assert result.error_category is ErrorCategory.INVALID_TARGET
    locator.click.assert_not_awaited()


async def test_no_retry_and_no_secret_in_error_after_uncertain_click(setup) -> None:
    executor, _, _, _, locator, _ = setup
    locator.click.side_effect = Error("failed after clicking https://secret.example/token")
    result = await executor.execute(action(target=TARGET))
    assert result.status is ActionExecutionStatus.FAILED
    assert result.error_category is None
    assert result.error == "Browser action could not complete"
    locator.click.assert_awaited_once()


async def test_invalid_attempt_and_programming_error_propagate(setup) -> None:
    executor, _, _, _, locator, _ = setup
    with pytest.raises(ValueError, match="positive integer"):
        await executor.execute(action(target=TARGET), attempt=0)
    locator.click.assert_not_awaited()
    locator.click.side_effect = AttributeError("implementation error")
    with pytest.raises(AttributeError):
        await executor.execute(action(target=TARGET))


async def test_cancellation_propagates_after_dispatch(setup) -> None:
    executor, _, _, _, locator, _ = setup
    entered = asyncio.Event()

    async def pending(**kwargs: object) -> None:
        entered.set()
        await asyncio.Future()

    locator.click.side_effect = pending
    task = asyncio.create_task(executor.execute(action(target=TARGET)))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    locator.click.assert_awaited_once()
