"""Regression tests for the second Module 1.1 audit: false success and hardening."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.errors import ErrorCategory
from grounded.models import (
    MAX_HISTORY,
    ActionExecutionStatus,
    ActionResult,
    ActionType,
    AgentAction,
    ArtifactRef,
    AssertionResult,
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
    VerificationResult,
    VerificationStatus,
    is_verified,
    safe_validation_errors,
    verification_coverage_errors,
    verification_errors,
)

S = ExecutionStatus
PASSED = VerificationStatus.PASSED
FAILED = VerificationStatus.FAILED
INCONCLUSIVE = VerificationStatus.INCONCLUSIVE
SECRET = "hunter2-SECRET"


def _pc(required: bool = True, expected: dict[str, Any] | None = None) -> PostCondition:
    return PostCondition(
        assertion_type=AssertionType.URL_MATCH,
        description="d",
        expected={"url": "https://a.test/done"} if expected is None else expected,
        required=required,
    )


def _action(*conditions: PostCondition, url: str = "https://a.test/") -> AgentAction:
    return AgentAction(
        observation_id=uuid4(),
        action_type=ActionType.NAVIGATE,
        value=url,
        postconditions=list(conditions) or [_pc()],
    )


class Attempt:
    """A fully valid verified attempt; tests override one thing at a time."""

    def __init__(self) -> None:
        self.condition = _pc()
        self.action = _action(self.condition)
        now = datetime.now(UTC)
        session = uuid4()
        self.before = Observation(
            observation_id=self.action.observation_id,
            session_id=session,
            source="fake",
            captured_at=now - timedelta(seconds=1),
            elements=[UIElement(element_id="e")],
        )
        self.action_result = ActionResult(
            action_id=self.action.action_id,
            execution_id=uuid4(),
            attempt=2,
            status=ActionExecutionStatus.SUCCEEDED,
            started_at=now,
            finished_at=now,
        )
        self.after = Observation(
            session_id=session,
            source="fake",
            captured_at=now + timedelta(seconds=1),
            elements=[UIElement(element_id="e")],
        )
        self.assertion = AssertionResult(
            postcondition_id=self.condition.postcondition_id,
            status=PASSED,
            observation_id=self.after.observation_id,
            evaluated_at=now + timedelta(seconds=2),
        )
        self.result = VerificationResult(
            action_id=self.action.action_id,
            execution_id=self.action_result.execution_id,
            attempt=2,
            status=PASSED,
            assertion_results=[self.assertion],
            verified_at=now + timedelta(seconds=3),
        )

    def errors(self, **changes: Any) -> list[str]:
        parts: dict[str, Any] = {
            "action": self.action,
            "action_result": self.action_result,
            "before": self.before,
            "after": self.after,
            "result": self.result,
            **changes,
        }
        return verification_errors(**parts)


# --- evidence is mandatory -------------------------------------------------------------


def test_passed_assertion_without_evidence_rejected() -> None:
    with pytest.raises(ValidationError, match="observation_id or evidence"):
        AssertionResult(postcondition_id=uuid4(), status=PASSED)


def test_passed_assertion_accepts_evidence_only() -> None:
    result = AssertionResult(
        postcondition_id=uuid4(), status=PASSED, evidence=[ArtifactRef(uri="artifact://e/1")]
    )
    assert result.observation_id is None


@pytest.mark.parametrize("status", [FAILED, INCONCLUSIVE])
def test_non_passed_assertion_needs_no_evidence(status: VerificationStatus) -> None:
    assert AssertionResult(postcondition_id=uuid4(), status=status).status is status


# --- binding and freshness -------------------------------------------------------------


def test_valid_attempt_is_verified() -> None:
    a = Attempt()
    assert a.errors() == []
    assert is_verified(a.action, a.action_result, a.before, a.after, a.result)


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"execution_id": uuid4()}, "this execution"),
        ({"execution_id": None}, "this execution"),
        ({"attempt": 1}, "different attempt"),
        ({"action_id": uuid4()}, "different action"),
        ({"verified_at": datetime(2000, 1, 1, tzinfo=UTC)}, "predates"),
    ],
)
def test_result_must_match_the_attempt(update: dict[str, Any], message: str) -> None:
    a = Attempt()
    errors = a.errors(result=a.result.model_copy(update=update))
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"observation_id": uuid4()}, "does not cite the after observation"),
        ({"evaluated_at": datetime(2000, 1, 1, tzinfo=UTC)}, "evaluated before"),
    ],
)
def test_stale_assertion_rejected(update: dict[str, Any], message: str) -> None:
    a = Attempt()
    stale = a.assertion.model_copy(update=update)
    errors = a.errors(result=a.result.model_copy(update={"assertion_results": [stale]}))
    assert any(message in e for e in errors), errors


def test_before_observation_cannot_verify() -> None:
    a = Attempt()
    reused = a.after.model_copy(update={"observation_id": a.action.observation_id})
    old = a.after.model_copy(update={"captured_at": datetime(2000, 1, 1, tzinfo=UTC)})
    for after in (reused, old):
        assert any("not captured after" in e for e in a.errors(after=after))


def test_refused_action_is_never_verified() -> None:
    a = Attempt()
    failed = {"status": ActionExecutionStatus.FAILED, "error": "x"}
    assert a.errors(action_result=a.action_result.model_copy(update=failed)) == []
    refused = a.action_result.model_copy(
        update={**failed, "error_category": ErrorCategory.SESSION_UNAVAILABLE}
    )
    assert a.errors(action_result=refused) == ["action was refused before dispatch"]


def test_before_observation_must_be_the_planned_one_and_precede_the_action() -> None:
    a = Attempt()
    other = a.before.model_copy(update={"observation_id": uuid4()})
    assert any("planned on" in e for e in a.errors(before=other))
    late = a.before.model_copy(update={"captured_at": a.after.captured_at})
    assert a.errors(before=late) == ["before observation was captured after the action started"]


def test_evidence_must_be_in_time_order() -> None:
    a = Attempt()
    early = a.assertion.model_copy(update={"evaluated_at": a.action_result.finished_at})
    assert a.errors(result=a.result.model_copy(update={"assertion_results": [early]})) == [
        "required assertion was evaluated before the after observation"
    ]
    hasty = a.result.model_copy(update={"verified_at": a.after.captured_at})
    assert a.errors(result=hasty) == ["verification predates a required assertion"]


def test_optional_assertion_need_not_cite_the_after_observation() -> None:
    a = Attempt()
    optional = _pc(required=False)
    action = a.action.model_copy(update={"postconditions": [a.condition, optional]})
    extra = AssertionResult(
        postcondition_id=optional.postcondition_id, status=INCONCLUSIVE, required=False
    )
    result = a.result.model_copy(update={"assertion_results": [a.assertion, extra]})
    assert a.errors(action=action, result=result) == []


def test_action_result_for_other_action_rejected() -> None:
    a = Attempt()
    other = a.action_result.model_copy(update={"action_id": uuid4()})
    assert any("action result" in e for e in a.errors(action_result=other))


def test_failed_result_is_not_verified_even_though_it_covers() -> None:
    a = Attempt()
    failed = a.assertion.model_copy(update={"status": FAILED})
    result = a.result.model_copy(update={"status": FAILED, "assertion_results": [failed]})
    assert verification_coverage_errors(a.action, result) == []
    assert not is_verified(a.action, a.action_result, a.before, a.after, result)


# --- optional postconditions -----------------------------------------------------------


@pytest.mark.parametrize("status", [FAILED, INCONCLUSIVE])
def test_optional_assertion_does_not_block_pass(status: VerificationStatus) -> None:
    required, optional = _pc(), _pc(required=False)
    action = _action(required, optional)
    result = VerificationResult(
        action_id=action.action_id,
        status=PASSED,
        assertion_results=[
            AssertionResult(
                postcondition_id=required.postcondition_id, status=PASSED, observation_id=uuid4()
            ),
            AssertionResult(
                postcondition_id=optional.postcondition_id, status=status, required=False
            ),
        ],
    )
    assert verification_coverage_errors(action, result) == []


def test_only_optional_assertions_is_inconclusive() -> None:
    optional = AssertionResult(
        postcondition_id=uuid4(), status=PASSED, required=False, observation_id=uuid4()
    )
    with pytest.raises(ValidationError, match="inconsistent"):
        VerificationResult(action_id=uuid4(), status=PASSED, assertion_results=[optional])


def test_required_assertion_cannot_be_downgraded_to_optional() -> None:
    first, second = _pc(), _pc()
    action = _action(first, second)
    result = VerificationResult(
        action_id=action.action_id,
        status=PASSED,
        assertion_results=[
            AssertionResult(
                postcondition_id=first.postcondition_id, status=PASSED, observation_id=uuid4()
            ),
            AssertionResult(
                postcondition_id=second.postcondition_id, status=FAILED, required=False
            ),
        ],
    )
    errors = verification_coverage_errors(action, result)
    assert any("misstates" in e for e in errors)
    assert any("did not pass" in e for e in errors)


# --- immutability ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda a: a.action.postconditions.clear(),
        lambda a: a.action.postconditions.append(_pc()),
        lambda a: a.condition.expected.update(url="https://a.test/error"),
        lambda a: a.result.assertion_results.clear(),
        lambda a: a.assertion.evidence.append(ArtifactRef(uri="artifact://e/1")),
        lambda a: a.action_result.evidence.append(ArtifactRef(uri="artifact://e/1")),
        lambda a: a.after.elements.clear(),
        lambda a: a.after.elements[0].attributes.update(x="y"),
    ],
)
def test_collections_cannot_be_mutated(mutate: Callable[[Attempt], object]) -> None:
    with pytest.raises(TypeError, match="read-only"):
        mutate(Attempt())


@pytest.mark.parametrize(
    ("target", "field", "value"),
    [
        ("condition", "required", False),
        ("condition", "expected", {"url": "https://a.test/error"}),
        ("condition", "assertion_type", AssertionType.ELEMENT_ABSENT),
        ("assertion", "status", FAILED),
        ("action", "postconditions", []),
    ],
)
def test_fields_cannot_be_reassigned(target: str, field: str, value: object) -> None:
    with pytest.raises(ValidationError, match="frozen"):
        setattr(getattr(Attempt(), target), field, value)


def test_nested_expected_values_and_domains_are_read_only() -> None:
    condition = _pc(expected={"rows": [{"id": 1}]})
    with pytest.raises(TypeError):
        condition.expected["rows"][0]["id"] = 2  # type: ignore[call-overload, index]
    with pytest.raises(TypeError):
        ExecutionConstraints(allowed_domains=["a.test"]).allowed_domains.append("*")


def test_frozen_models_still_copy_and_round_trip() -> None:
    action = _action(_pc(expected={"rows": [{"id": 1}]}))
    for clone in (
        copy.deepcopy(action),
        action.model_copy(deep=True),
        AgentAction.model_validate_json(action.model_dump_json()),
    ):
        assert clone == action
        with pytest.raises(TypeError):
            clone.postconditions.clear()


# --- postcondition content -------------------------------------------------------------


@pytest.mark.parametrize(
    "expected",
    [{"url": ""}, {"url": "  "}, {"": None}, {" ": "x"}, {"a": None, "b": []}, {"a": {}}],
)
def test_trivial_expected_rejected(expected: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _pc(expected=expected)


@pytest.mark.parametrize("expected", [{"checked": False}, {"count": 0}, {"sel": "#q", "v": ""}])
def test_falsy_but_meaningful_expected_accepted(expected: dict[str, Any]) -> None:
    assert _pc(expected=expected).expected == expected


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_non_finite_expected_rejected(bad: float) -> None:
    with pytest.raises(ValidationError, match="non-finite"):
        _pc(expected={"v": [bad]})


# --- time ------------------------------------------------------------------------------


@pytest.mark.parametrize("terminal", [S.FAILED, S.CANCELLED])
def test_clock_step_backwards_does_not_block_ending(terminal: ExecutionStatus) -> None:
    ahead = datetime.now(UTC) + timedelta(minutes=5)
    state = ExecutionState(task_id=uuid4()).transition(S.OBSERVING, at=ahead)
    ended = state.transition(terminal)
    assert ended.status is terminal
    assert ended.updated_at == ahead


def test_out_of_range_timestamp_is_a_validation_error() -> None:
    with pytest.raises(ValidationError, match="out of range"):
        TaskRequest.model_validate_json('{"goal":"x","created_at":"0001-01-01T00:00:00+01:00"}')


# --- secrets ---------------------------------------------------------------------------


def test_secrets_stay_out_of_repr_and_error_text() -> None:
    typed = AgentAction(
        observation_id=uuid4(),
        action_type=ActionType.TYPE,
        target=ElementTarget(name="password"),
        value=SECRET,
        postconditions=[_pc(expected={"value": SECRET})],
    )
    assert SECRET not in repr(typed)
    assert SECRET not in repr(TaskRequest(goal="x", parameters={"password": SECRET}))
    with pytest.raises(ValidationError) as caught:
        TaskRequest(goal="x", parameters={"password": SECRET, "pad": "a" * 70_000})
    assert SECRET not in str(caught.value)
    assert SECRET not in str(safe_validation_errors(caught.value))


def test_malformed_url_errors_do_not_quote_credentials() -> None:
    url = f"https://user:{SECRET}@evil\u2100.test/"
    for build in (lambda: _action(url=url), lambda: ArtifactRef(uri=url)):
        with pytest.raises(ValidationError, match="malformed") as caught:
            build()
        assert SECRET not in str(caught.value)
        assert SECRET not in str(safe_validation_errors(caught.value))


# --- navigate urls ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "https:",
        "http:///nohost",
        "https://evil.test\\@good.test/",
        "https://user:pw@a.test/",
        "https://user@a.test/",
        "https://a.test/\r\nX: y",
        "https://a.test/\x00",
        "about:whatever",
    ],
)
def test_unsafe_navigate_url_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        _action(url=url)


# --- history limit ---------------------------------------------------------------------


def _planning_with(length: int) -> ExecutionState:
    """A PLANNING state with exactly ``length`` transitions."""
    state = ExecutionState(task_id=uuid4()).transition(S.OBSERVING)
    while len(state.history) < length - 2:
        state = state.transition(S.RECOVERING if state.status is S.OBSERVING else S.OBSERVING)
    if state.status is S.OBSERVING:
        state = state.transition(S.RECOVERING)
    if len(state.history) < length - 1:
        state = state.transition(S.OBSERVING).transition(S.PLANNING)
    else:
        state = state.transition(S.PLANNING)
    assert len(state.history) == length
    return state


def test_last_allowed_execution_can_still_be_verified_and_completed() -> None:
    state = _planning_with(MAX_HISTORY - 4).transition(S.EXECUTING)
    state = state.transition(S.VERIFYING).transition(S.COMPLETED)
    assert len(state.history) == MAX_HISTORY - 1


def test_executing_refused_without_room_to_verify() -> None:
    state = _planning_with(MAX_HISTORY - 2)
    with pytest.raises(InvalidTransitionError, match="no room to verify"):
        state.transition(S.EXECUTING)
    assert state.transition(S.FAILED).status is S.FAILED
