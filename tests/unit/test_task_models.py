from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from grounded.models import (
    EnvironmentType,
    ExecutionConstraints,
    ExecutionMode,
    TaskRequest,
)


def test_valid_task_request_defaults() -> None:
    task = TaskRequest(goal="  Download the invoice  ")
    assert task.goal == "Download the invoice"
    assert task.environment_type is EnvironmentType.BROWSER
    assert task.mode is ExecutionMode.EXPLORATORY
    assert task.created_at.tzinfo is not None
    assert task.constraints == ExecutionConstraints()


def test_task_ids_are_unique_and_defaults_not_shared() -> None:
    a, b = TaskRequest(goal="a"), TaskRequest(goal="b")
    assert a.task_id != b.task_id
    with pytest.raises(TypeError, match="read-only"):
        a.parameters["k"] = "v"
    assert a.parameters == b.parameters == {}
    assert a.parameters is not b.parameters
    assert a.constraints is not b.constraints


@pytest.mark.parametrize("goal", ["", "   ", "\n\t"])
def test_blank_goal_rejected(goal: str) -> None:
    with pytest.raises(ValidationError):
        TaskRequest(goal=goal)


def test_missing_goal_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskRequest()  # type: ignore[call-arg]


def test_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskRequest(goal="x", surprise=1)  # type: ignore[call-arg]


def test_assignment_is_validated() -> None:
    task = TaskRequest(goal="x")
    with pytest.raises(ValidationError):
        task.goal = "  "  # type: ignore[misc]


def test_invalid_enum_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskRequest.model_validate({"goal": "x", "environment_type": "mainframe"})


def test_naive_timestamp_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskRequest(goal="x", created_at=datetime(2026, 1, 1))


def test_timestamp_normalized_to_utc() -> None:
    plus_two = timezone(timedelta(hours=2))
    task = TaskRequest(goal="x", created_at=datetime(2026, 1, 1, 12, tzinfo=plus_two))
    assert task.created_at == datetime(2026, 1, 1, 10, tzinfo=UTC)
    assert task.created_at.utcoffset() == timedelta(0)


def test_non_json_parameters_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskRequest(goal="x", parameters={"f": object()})  # type: ignore[dict-item]


def test_constraints_valid() -> None:
    c = ExecutionConstraints(
        max_steps=10,
        max_duration_seconds=30.5,
        max_retries=0,
        max_tokens=1000,
        max_cost_usd=0,
        allowed_domains=["example.test"],
    )
    assert c.max_retries == 0
    assert c.max_cost_usd == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_steps": 0},
        {"max_steps": -1},
        {"max_duration_seconds": 0},
        {"max_duration_seconds": -0.1},
        {"max_retries": -1},
        {"max_tokens": 0},
        {"max_cost_usd": -0.01},
        {"allowed_domains": [" "]},
    ],
)
def test_constraint_boundaries_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ExecutionConstraints(**kwargs)  # type: ignore[arg-type]


def test_task_request_round_trip() -> None:
    task = TaskRequest(
        goal="x",
        constraints=ExecutionConstraints(max_steps=3, allowed_domains=["a.test"]),
        parameters={"n": 1, "nested": {"ok": [True, None, "s"]}},
    )
    restored = TaskRequest.model_validate_json(task.model_dump_json())
    assert restored == task
    assert TaskRequest.model_validate(task.model_dump(mode="json")) == task
