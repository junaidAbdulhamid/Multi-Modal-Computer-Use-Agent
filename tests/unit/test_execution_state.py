from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import product
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    TERMINAL_STATUSES,
    TRANSITIONS,
    ExecutionState,
    ExecutionStatus,
    InvalidTransitionError,
)

S = ExecutionStatus
ACTIVE = [s for s in S if s not in TERMINAL_STATUSES]


def state_at(status: ExecutionStatus) -> ExecutionState:
    """Reach ``status`` through legal transitions (shortest path from PENDING)."""
    paths: dict[ExecutionStatus, ExecutionState] = {S.PENDING: ExecutionState(task_id=uuid4())}
    queue = [S.PENDING]
    while queue:
        current = queue.pop(0)
        for target in sorted(TRANSITIONS[current]):
            if target not in paths:
                paths[target] = paths[current].transition(target)
                queue.append(target)
    return paths[status]


def test_nine_states_and_pending_default() -> None:
    assert len(S) == 9
    assert ExecutionState(task_id=uuid4()).status is S.PENDING


def test_happy_path_to_completion() -> None:
    state = ExecutionState(task_id=uuid4())
    for target in (S.OBSERVING, S.PLANNING, S.EXECUTING, S.VERIFYING, S.COMPLETED):
        state = state.transition(target)
    assert state.status is S.COMPLETED
    assert state.is_terminal
    assert [t.to_status for t in state.history] == [
        S.OBSERVING,
        S.PLANNING,
        S.EXECUTING,
        S.VERIFYING,
        S.COMPLETED,
    ]


def test_transition_returns_new_state_and_leaves_original_unchanged() -> None:
    original = ExecutionState(task_id=uuid4())
    moved = original.transition(S.OBSERVING, reason="start")
    assert original.status is S.PENDING
    assert original.history == ()
    assert moved.execution_id == original.execution_id
    assert moved.history[0].reason == "start"


def test_direct_status_mutation_is_blocked() -> None:
    state = ExecutionState(task_id=uuid4())
    with pytest.raises(ValidationError):
        state.status = S.COMPLETED  # type: ignore[misc]


@pytest.mark.parametrize(("source", "target"), list(product(S, S)))
def test_full_transition_matrix(source: ExecutionStatus, target: ExecutionStatus) -> None:
    state = state_at(source)
    legal = target in TRANSITIONS[source]
    assert state.can_transition(target) is legal
    if legal:
        assert state.transition(target).status is target
    else:
        with pytest.raises(InvalidTransitionError):
            state.transition(target)


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATUSES))
def test_terminal_states_are_protected(terminal: ExecutionStatus) -> None:
    assert TRANSITIONS[terminal] == frozenset()
    state = state_at(terminal)
    for target in S:
        with pytest.raises(InvalidTransitionError):
            state.transition(target)


@pytest.mark.parametrize("source", ACTIVE)
@pytest.mark.parametrize("target", [S.FAILED, S.CANCELLED])
def test_failure_and_cancellation_from_every_nonterminal_state(
    source: ExecutionStatus, target: ExecutionStatus
) -> None:
    result = state_at(source).transition(target, reason="stop")
    assert result.status is target
    assert result.is_terminal


@pytest.mark.parametrize("source", ACTIVE)
def test_self_transitions_are_illegal(source: ExecutionStatus) -> None:
    with pytest.raises(InvalidTransitionError):
        state_at(source).transition(source)


def test_completion_only_reachable_from_verifying() -> None:
    sources = [s for s in S if S.COMPLETED in TRANSITIONS[s]]
    assert sources == [S.VERIFYING]


def test_recovery_enters_and_exits_legally() -> None:
    for source in (S.OBSERVING, S.PLANNING, S.EXECUTING, S.VERIFYING):
        recovering = state_at(source).transition(S.RECOVERING)
        assert recovering.transition(S.OBSERVING).status is S.OBSERVING
        assert recovering.transition(S.PLANNING).status is S.PLANNING
    recovering = state_at(S.RECOVERING)
    for illegal in (S.EXECUTING, S.VERIFYING, S.COMPLETED, S.PENDING, S.RECOVERING):
        with pytest.raises(InvalidTransitionError):
            recovering.transition(illegal)
    assert state_at(S.PENDING).can_transition(S.RECOVERING) is False


def test_recovery_loop_then_cancel() -> None:
    start = state_at(S.EXECUTING)
    state = start.transition(S.RECOVERING).transition(S.OBSERVING).transition(S.RECOVERING)
    state = state.transition(S.CANCELLED)
    assert state.status is S.CANCELLED
    assert len(state.history) == len(start.history) + 4


def test_transition_time_must_not_go_backwards() -> None:
    state = state_at(S.PENDING)
    earlier = state.updated_at - timedelta(seconds=5)
    with pytest.raises(InvalidTransitionError, match="precedes"):
        state.transition(S.OBSERVING, at=earlier)


def test_naive_transition_time_rejected() -> None:
    state = state_at(S.PENDING)
    with pytest.raises(InvalidTransitionError, match="timezone-aware"):
        state.transition(S.OBSERVING, at=datetime(2030, 1, 1))


def test_explicit_utc_time_recorded() -> None:
    state = state_at(S.PENDING)
    when = datetime.now(UTC) + timedelta(seconds=1)
    moved = state.transition(S.OBSERVING, at=when)
    assert moved.updated_at == when
    assert moved.history[0].at == when


def test_execution_state_round_trip() -> None:
    state = state_at(S.PENDING).transition(S.OBSERVING).transition(S.FAILED, reason="x")
    assert ExecutionState.model_validate_json(state.model_dump_json()) == state


def test_unknown_state_field_rejected() -> None:
    with pytest.raises(ValidationError):
        ExecutionState(task_id=uuid4(), retries=3)  # type: ignore[call-arg]
