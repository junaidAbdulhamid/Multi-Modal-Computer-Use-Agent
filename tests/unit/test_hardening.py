"""Regression tests for audit findings 6-11 (input hardening)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    MAX_HISTORY,
    ActionExecutionStatus,
    ActionResult,
    ActionType,
    AgentAction,
    ArtifactRef,
    AssertionType,
    ElementTarget,
    ExecutionConstraints,
    ExecutionState,
    ExecutionStatus,
    InvalidTransitionError,
    Observation,
    PostCondition,
    TaskRequest,
    UIElement,
)

S = ExecutionStatus


def _action(action_type: ActionType, value: str | None) -> AgentAction:
    return AgentAction(
        observation_id=uuid4(),
        action_type=action_type,
        value=value,
        postconditions=[
            PostCondition(
                assertion_type=AssertionType.URL_MATCH, description="d", expected={"a": 1}
            )
        ],
    )


# --- 6: NAVIGATE / KEYBOARD_PRESS values -----------------------------------------------


@pytest.mark.parametrize("action_type", [ActionType.NAVIGATE, ActionType.KEYBOARD_PRESS])
@pytest.mark.parametrize("value", [" ", "\t\n"])
def test_whitespace_only_value_rejected(action_type: ActionType, value: str) -> None:
    with pytest.raises(ValidationError, match="nonblank"):
        _action(action_type, value)


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "JaVaScRiPt:alert(1)",
        "  javascript:alert(1)",
        "java\tscript:alert(1)",
        "data:text/html,<script>1</script>",
        "vbscript:x",
        "example.test/no-scheme",
        "ftp://example.test/",
        "file:///etc/passwd",
    ],
)
def test_dangerous_navigate_schemes_rejected(url: str) -> None:
    with pytest.raises(ValidationError, match="scheme"):
        _action(ActionType.NAVIGATE, url)


@pytest.mark.parametrize(
    "url",
    ["https://example.test/", "http://localhost:8000/x", "about:blank"],
)
def test_allowed_navigate_schemes_accepted(url: str) -> None:
    assert _action(ActionType.NAVIGATE, url).value == url


def test_type_action_may_contain_whitespace_text() -> None:
    action = AgentAction(
        observation_id=uuid4(),
        action_type=ActionType.TYPE,
        target=ElementTarget(name="q"),
        value="  ",
        postconditions=[
            PostCondition(
                assertion_type=AssertionType.INPUT_VALUE, description="d", expected={"a": 1}
            )
        ],
    )
    assert action.value == "  "


# --- 7: strict coercion ----------------------------------------------------------------


def test_bool_fields_are_strict() -> None:
    for bad in ("yes", 1, "true"):
        with pytest.raises(ValidationError):
            UIElement(element_id="e", visible=bad)  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            PostCondition(
                assertion_type=AssertionType.URL_MATCH,
                description="d",
                expected={"a": 1},
                required=bad,  # type: ignore[arg-type]
            )


def test_int_and_float_fields_are_strict() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        ActionResult(
            action_id=uuid4(),
            status=ActionExecutionStatus.SUCCEEDED,
            started_at=now,
            finished_at=now,
            attempt=1.0,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        ExecutionConstraints(max_steps="5")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ExecutionConstraints(max_steps=True)
    with pytest.raises(ValidationError):
        ExecutionConstraints(max_cost_usd="1.5")  # type: ignore[arg-type]
    assert ExecutionConstraints(max_cost_usd=2).max_cost_usd == 2.0


def test_json_round_trip_still_works_under_strict_fields() -> None:
    c = ExecutionConstraints(max_steps=3, max_cost_usd=1.5, max_duration_seconds=2)
    assert ExecutionConstraints.model_validate_json(c.model_dump_json()) == c


# --- 8: size limits and control characters ---------------------------------------------


def test_goal_length_boundary() -> None:
    assert len(TaskRequest(goal="a" * 10_000).goal) == 10_000
    with pytest.raises(ValidationError):
        TaskRequest(goal="a" * 10_001)


@pytest.mark.parametrize("goal", ["a\x00b", "a\x07b", "a\x7fb"])
def test_control_characters_rejected(goal: str) -> None:
    with pytest.raises(ValidationError, match="control"):
        TaskRequest(goal=goal)


def test_tabs_and_newlines_allowed_in_goal() -> None:
    assert TaskRequest(goal="line1\nline2\tx").goal == "line1\nline2\tx"


def test_parameters_size_limit() -> None:
    TaskRequest(goal="x", parameters={"k": "a" * 1000})
    with pytest.raises(ValidationError, match="exceed"):
        TaskRequest(goal="x", parameters={"k": "a" * 70_000})


def test_action_value_and_target_length_limits() -> None:
    with pytest.raises(ValidationError):
        _action(ActionType.NAVIGATE, "https://x.test/" + "a" * 10_000)
    with pytest.raises(ValidationError, match="exceeds"):
        ElementTarget(name="a" * 2_001)
    assert ElementTarget(name="a" * 2_000).name == "a" * 2_000


def test_element_count_and_uri_length_limits() -> None:
    with pytest.raises(ValidationError):
        Observation(
            session_id=uuid4(),
            source="x",
            elements=[UIElement(element_id=str(i)) for i in range(10_001)],
        )
    with pytest.raises(ValidationError):
        ArtifactRef(uri="artifact://" + "a" * 2_048)


# --- 9: allowed_domains ----------------------------------------------------------------


@pytest.mark.parametrize(
    "domain",
    [
        "https://evil.com/x",
        "*",
        "evil.com/path",
        "evil.com:8080",
        "a b.com",
        "-a.com",
        "a..com",
        ".a.com",
        "a" * 64 + ".com",
        "ex_ample.com",
        "*.*.com",
        "user@evil.com",
    ],
)
def test_invalid_domains_rejected(domain: str) -> None:
    with pytest.raises(ValidationError, match="invalid domain"):
        ExecutionConstraints(allowed_domains=[domain])


def test_valid_domains_accepted_and_normalized() -> None:
    c = ExecutionConstraints(
        allowed_domains=[" Example.COM ", "*.example.org", "localhost", "127.0.0.1"]
    )
    assert c.allowed_domains == ["example.com", "*.example.org", "localhost", "127.0.0.1"]


def test_domain_count_limit() -> None:
    with pytest.raises(ValidationError):
        ExecutionConstraints(allowed_domains=[f"d{i}.test" for i in range(1_001)])


# --- 10: artifact URIs -----------------------------------------------------------------


@pytest.mark.parametrize(
    "uri",
    [
        "file:///etc/passwd",
        "../../etc/passwd",
        "/etc/passwd",
        "http://internal.test/x",
        "javascript:alert(1)",
        "artifact://store/../secret",
        "artifact://store/%2e%2e/secret",
        "artifact://store\\..\\secret",
        "s3://bucket/a\x00b",
    ],
)
def test_unsafe_artifact_uris_rejected(uri: str) -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(uri=uri)


@pytest.mark.parametrize(
    "uri",
    ["artifact://screens/1.png", "s3://bucket/dom.html", "gs://b/o", "https://cdn.test/a.png"],
)
def test_allowed_artifact_uris_accepted(uri: str) -> None:
    assert ArtifactRef(uri=uri).uri == uri


# --- 11: bounded history ---------------------------------------------------------------


def _loop_to(length: int) -> ExecutionState:
    state = ExecutionState(task_id=uuid4()).transition(S.OBSERVING)
    while len(state.history) < length:
        state = state.transition(S.RECOVERING if state.status is S.OBSERVING else S.OBSERVING)
    return state


def test_history_limit_still_allows_ending_the_execution() -> None:
    state = _loop_to(MAX_HISTORY - 1)
    assert len(state.history) == MAX_HISTORY - 1
    with pytest.raises(InvalidTransitionError, match="history limit"):
        state.transition(S.RECOVERING if state.status is S.OBSERVING else S.OBSERVING)
    for terminal in (S.FAILED, S.CANCELLED):
        assert state.transition(terminal).status is terminal
    assert len(state.transition(S.FAILED).history) == MAX_HISTORY


def test_history_over_limit_rejected_on_construction() -> None:
    state = _loop_to(MAX_HISTORY - 1).transition(S.FAILED)
    extra = state.history[0]
    with pytest.raises(ValidationError, match="exceeds"):
        ExecutionState(
            task_id=uuid4(),
            status=state.status,
            updated_at=state.updated_at,
            created_at=state.created_at,
            history=(*state.history, extra),
        )
