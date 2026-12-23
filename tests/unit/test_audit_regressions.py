"""Regression tests for the Module 1.1 code audit (findings 1-5)."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    ActionType,
    AgentAction,
    AssertionResult,
    AssertionType,
    BoundingBox,
    ExecutionConstraints,
    ExecutionState,
    ExecutionStatus,
    PostCondition,
    StateTransition,
    TaskRequest,
    VerificationResult,
    VerificationStatus,
    verification_coverage_errors,
)

PASSED = VerificationStatus.PASSED
FAILED = VerificationStatus.FAILED


def _action(*conditions: PostCondition) -> AgentAction:
    return AgentAction(
        observation_id=uuid4(),
        action_type=ActionType.NAVIGATE,
        value="https://example.test",
        postconditions=list(conditions),
    )


def _pc(required: bool = True) -> PostCondition:
    return PostCondition(
        assertion_type=AssertionType.URL_MATCH,
        description="d",
        expected={"u": 1},
        required=required,
    )


def _result(action: AgentAction, *assertions: AssertionResult, status: VerificationStatus):  # type: ignore[no-untyped-def]
    return VerificationResult(
        action_id=action.action_id, status=status, assertion_results=list(assertions)
    )


def _assertion(pc: PostCondition, status: VerificationStatus = PASSED) -> AssertionResult:
    return AssertionResult(
        postcondition_id=pc.postcondition_id,
        status=status,
        required=pc.required,
        observation_id=uuid4(),
    )


# --- Finding 1: verification coverage -------------------------------------------------


def test_coverage_ok_when_all_required_postconditions_pass() -> None:
    a, b = _pc(), _pc()
    action = _action(a, b)
    result = _result(action, _assertion(a), _assertion(b), status=PASSED)
    assert verification_coverage_errors(action, result) == []


def test_passed_with_unrelated_assertion_is_flagged() -> None:
    action = _action(_pc())
    result = _result(action, _assertion(_pc()), status=PASSED)
    errors = verification_coverage_errors(action, result)
    assert any("unknown postcondition" in e for e in errors)
    assert any("not assessed" in e for e in errors)


def test_missing_required_assertion_is_flagged() -> None:
    a, b = _pc(), _pc()
    action = _action(a, b)
    result = _result(action, _assertion(a), status=PASSED)
    assert any("not assessed" in e for e in verification_coverage_errors(action, result))


def test_result_for_other_action_is_flagged() -> None:
    a = _pc()
    action = _action(a)
    other = _result(_action(a), _assertion(a), status=PASSED)
    assert any("different action" in e for e in verification_coverage_errors(action, other))


def test_optional_postcondition_may_be_unassessed() -> None:
    required, optional = _pc(), _pc(required=False)
    action = _action(required, optional)
    result = _result(action, _assertion(required), status=PASSED)
    assert verification_coverage_errors(action, result) == []


# --- Finding 2: state machine bypass ----------------------------------------------------


def test_cannot_construct_state_at_terminal_without_history() -> None:
    with pytest.raises(ValidationError, match="status does not match history"):
        ExecutionState(task_id=uuid4(), status=ExecutionStatus.COMPLETED)


def test_model_copy_cannot_skip_transitions() -> None:
    state = ExecutionState(task_id=uuid4())
    with pytest.raises(ValidationError):
        state.model_copy(update={"status": ExecutionStatus.COMPLETED})


def test_inconsistent_history_rejected() -> None:
    bogus = StateTransition(
        from_status=ExecutionStatus.COMPLETED,
        to_status=ExecutionStatus.EXECUTING,
        at=datetime.now(UTC),
    )
    with pytest.raises(ValidationError):
        ExecutionState(task_id=uuid4(), history=(bogus,))


def test_illegal_transition_in_history_rejected() -> None:
    skip = StateTransition(
        from_status=ExecutionStatus.PENDING,
        to_status=ExecutionStatus.COMPLETED,
        at=datetime.now(UTC),
    )
    with pytest.raises(ValidationError, match="illegal transition"):
        ExecutionState(
            task_id=uuid4(),
            status=ExecutionStatus.COMPLETED,
            updated_at=skip.at,
            history=(skip,),
        )


def test_valid_state_survives_model_copy_and_round_trip() -> None:
    state = ExecutionState(task_id=uuid4()).transition(ExecutionStatus.OBSERVING)
    assert state.model_copy() == state
    assert ExecutionState.model_validate_json(state.model_dump_json()) == state


# --- Finding 3: action invariants -------------------------------------------------------


def test_model_copy_cannot_drop_postconditions() -> None:
    action = _action(_pc())
    with pytest.raises(ValidationError):
        action.model_copy(update={"postconditions": []})


def test_duplicate_postcondition_ids_rejected() -> None:
    p = _pc()
    with pytest.raises(ValidationError, match="unique"):
        _action(p, p)


# --- Finding 4: non-finite numbers ------------------------------------------------------


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_constraints_reject_non_finite(value: float) -> None:
    with pytest.raises(ValidationError):
        ExecutionConstraints(max_cost_usd=value)
    with pytest.raises(ValidationError):
        ExecutionConstraints(max_duration_seconds=value)


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_bounding_box_rejects_non_finite(value: float) -> None:
    for field in ("x", "y", "width", "height"):
        kwargs = {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0, field: value}
        with pytest.raises(ValidationError):
            BoundingBox(**kwargs)


# --- Finding 5: lossless JSON parameters ------------------------------------------------


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_parameters_reject_non_finite_anywhere(bad: float) -> None:
    for params in ({"a": bad}, {"a": [1, {"b": bad}]}):
        with pytest.raises(ValidationError, match="non-finite"):
            TaskRequest.model_validate({"goal": "x", "parameters": params})


def test_finite_parameters_round_trip_losslessly() -> None:
    task = TaskRequest(goal="x", parameters={"a": 1.5, "b": [0.0, -2.25]})
    assert TaskRequest.model_validate_json(task.model_dump_json()) == task
