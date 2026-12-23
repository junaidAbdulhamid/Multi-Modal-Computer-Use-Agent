"""Frozen action, result, scope and lineage contracts."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.errors import (
    AmbiguousTargetError,
    ErrorCategory,
    InvalidTargetError,
    SessionUnavailableError,
    TargetNotFoundError,
    UnauthorizedSessionError,
    UnsupportedActionError,
)
from grounded.interfaces import ArtifactSink
from grounded.models import (
    ActionExecutionStatus,
    ActionResult,
    ActionType,
    AgentAction,
    AssertionType,
    ElementTarget,
    ExecutionScope,
    Observation,
    PostCondition,
    ScrollDirection,
    ScrollParameters,
    SessionOwner,
    UIElement,
    WaitCondition,
    WaitParameters,
    observation_lineage_errors,
)
from grounded.models.base import utc_now
from tests.fakes.artifact_sink import FakeArtifactSink

TARGET = ElementTarget(selector="#x")
SCROLL = ScrollParameters(direction=ScrollDirection.DOWN, amount_px=100)
WAIT_VISIBLE = WaitParameters(condition=WaitCondition.ELEMENT_VISIBLE)
WAIT_LOADED = WaitParameters(condition=WaitCondition.PAGE_LOADED)


def make(action_type: ActionType, **fields: Any) -> AgentAction:
    condition = PostCondition(
        assertion_type=AssertionType.STATE_CHANGE, description="d", expected={"changed": True}
    )
    return AgentAction(
        observation_id=uuid4(), action_type=action_type, postconditions=[condition], **fields
    )


@pytest.mark.parametrize(
    ("action_type", "fields"),
    [
        (ActionType.NAVIGATE, {"value": "https://example.test/"}),
        (ActionType.CLICK, {"target": TARGET}),
        (ActionType.TYPE, {"target": TARGET, "value": "text"}),
        (ActionType.SELECT, {"target": TARGET, "value": "blue"}),
        (ActionType.DOWNLOAD, {"target": TARGET}),
        (ActionType.SCROLL, {"parameters": SCROLL}),
        (ActionType.SCROLL, {"parameters": SCROLL, "target": TARGET}),
        (ActionType.KEYBOARD_PRESS, {"value": "Enter"}),
        (ActionType.KEYBOARD_PRESS, {"value": "Control+a", "target": TARGET}),
        (ActionType.WAIT, {"parameters": WAIT_VISIBLE, "target": TARGET}),
        (ActionType.WAIT, {"parameters": WAIT_LOADED}),
    ],
)
def test_accepted_shapes_round_trip(action_type: ActionType, fields: dict[str, Any]) -> None:
    action = make(action_type, **fields)
    assert AgentAction.model_validate_json(action.model_dump_json()) == action


@pytest.mark.parametrize(
    ("action_type", "fields"),
    [
        (ActionType.NAVIGATE, {"value": "https://example.test/", "target": TARGET}),
        (ActionType.CLICK, {"target": TARGET, "value": "x"}),
        (ActionType.CLICK, {"target": TARGET, "parameters": SCROLL}),
        (ActionType.DOWNLOAD, {"target": TARGET, "value": "x"}),
        (ActionType.SCROLL, {}),
        (ActionType.SCROLL, {"parameters": WAIT_LOADED}),
        (ActionType.SCROLL, {"parameters": SCROLL, "value": "x"}),
        (ActionType.WAIT, {}),
        (ActionType.WAIT, {"parameters": SCROLL}),
        (ActionType.WAIT, {"parameters": WAIT_VISIBLE}),
        (ActionType.WAIT, {"parameters": WAIT_LOADED, "target": TARGET}),
        (ActionType.KEYBOARD_PRESS, {"value": "rm -rf"}),
        (ActionType.KEYBOARD_PRESS, {"value": "Hyper+a"}),
    ],
)
def test_rejected_shapes(action_type: ActionType, fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make(action_type, **fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"direction": "down", "amount_px": 0},
        {"direction": "down", "amount_px": "5"},
        {"direction": "sideways", "amount_px": 5},
    ],
)
def test_bad_scroll_parameters(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ScrollParameters(**fields)


@pytest.mark.parametrize("timeout_ms", [0, 300_001])
def test_wait_is_bounded(timeout_ms: int) -> None:
    with pytest.raises(ValidationError):
        WaitParameters(condition=WaitCondition.PAGE_LOADED, timeout_ms=timeout_ms)


def _result(status: ActionExecutionStatus, **fields: Any) -> ActionResult:
    now = utc_now()
    return ActionResult(action_id=uuid4(), status=status, started_at=now, finished_at=now, **fields)


def test_error_category_only_on_failure() -> None:
    category = ErrorCategory.INVALID_TARGET
    failed = _result(ActionExecutionStatus.FAILED, error="refused", error_category=category)
    assert ActionResult.model_validate_json(failed.model_dump_json()) == failed
    for status in (ActionExecutionStatus.SUCCEEDED, ActionExecutionStatus.TIMED_OUT):
        with pytest.raises(ValidationError, match="error_category"):
            _result(status, error="e", error_category=category)


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (UnauthorizedSessionError, ErrorCategory.UNAUTHORIZED_SESSION),
        (SessionUnavailableError, ErrorCategory.SESSION_UNAVAILABLE),
        (InvalidTargetError, ErrorCategory.INVALID_TARGET),
        (TargetNotFoundError, ErrorCategory.INVALID_TARGET),
        (AmbiguousTargetError, ErrorCategory.INVALID_TARGET),
        (UnsupportedActionError, ErrorCategory.UNSUPPORTED_ACTION),
    ],
)
def test_error_categories(error: type[Exception], category: ErrorCategory) -> None:
    assert error.category is category  # type: ignore[attr-defined]


def _scope() -> ExecutionScope:
    owner = SessionOwner(tenant_id=uuid4(), task_id=uuid4(), execution_id=uuid4())
    return ExecutionScope(owner=owner, session_id=uuid4())


def test_scope_is_immutable_and_closed() -> None:
    scope = _scope()
    with pytest.raises(ValidationError):
        scope.session_id = uuid4()  # type: ignore[misc]
    with pytest.raises(ValidationError):
        ExecutionScope.model_validate({**scope.model_dump(), "token": "x"})


def test_observation_lineage() -> None:
    scope = _scope()
    action = make(ActionType.CLICK, target=TARGET)
    observation = Observation(
        observation_id=action.observation_id,
        session_id=scope.session_id,
        source="test",
        elements=[UIElement(element_id="e")],
    )
    assert observation_lineage_errors(scope, action, observation) == []
    other = observation.model_copy(update={"observation_id": uuid4(), "session_id": uuid4()})
    assert len(observation_lineage_errors(scope, action, other)) == 2


async def test_fake_artifact_sink(tmp_path: Path) -> None:
    source = tmp_path / "secret-name.txt"
    source.write_bytes(b"data")
    sink: ArtifactSink = FakeArtifactSink()
    ref = await sink.store(_scope(), source, content_type="text/plain")
    assert ref.sha256 is not None
    assert "secret-name" not in ref.uri
    assert source.exists()
