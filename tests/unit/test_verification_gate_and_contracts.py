"""Regressions for evidence binding and contract validation."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    ActionResult,
    AgentAction,
    ArtifactRef,
    AssertionResult,
    Observation,
    PostCondition,
    TaskRequest,
    VerificationResult,
    verification_errors,
)
from grounded.models.base import utc_now


def _errors(
    *, same_session: bool = True, cite_after: bool = True, status: str = "succeeded"
) -> str:
    condition = PostCondition(assertion_type="url_match", description="d", expected={"url": "x"})
    session = uuid4()
    screenshot = ArtifactRef(uri="artifact://shot/1")
    before = Observation(session_id=session, source="s", screenshot=screenshot)
    action = AgentAction(
        observation_id=before.observation_id,
        action_type="navigate",
        value="https://example.com",
        postconditions=[condition],
    )
    now, execution = utc_now(), uuid4()
    action_result = ActionResult(
        action_id=action.action_id,
        execution_id=execution,
        status=status,
        error=None if status == "succeeded" else "timeout",
        started_at=now,
        finished_at=now,
    )
    after = Observation(
        session_id=session if same_session else uuid4(), source="s", screenshot=screenshot
    )
    assertion = AssertionResult(
        postcondition_id=condition.postcondition_id,
        status="passed",
        observation_id=after.observation_id if cite_after else None,
        evidence=[ArtifactRef(uri="https://example.com/proof.png")],
    )
    result = VerificationResult(
        action_id=action.action_id,
        execution_id=execution,
        status="passed",
        assertion_results=[assertion],
    )
    return "; ".join(verification_errors(action, action_result, before, after, result))


def test_after_observation_from_another_session_is_rejected() -> None:
    assert "different session" in _errors(same_session=False)


def test_evidence_without_after_observation_is_rejected() -> None:
    assert "does not cite" in _errors(cite_after=False)


def test_outcome_can_verify_after_a_timed_out_action() -> None:
    assert _errors(status="timed_out") == ""


@pytest.mark.parametrize(
    "uri", ["https:", "https:///path", "s3:", "gs:/x", "artifact:", "artifact:/"]
)
def test_artifact_uri_must_identify_something(uri: str) -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(uri=uri)


@pytest.mark.parametrize("expected", [{"a": {"b": ""}}, {"a": [None]}, {"a": [""]}, {"a": [{}]}])
def test_nested_blank_expectation_is_rejected(expected: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        PostCondition(assertion_type="url_match", description="d", expected=expected)


def test_task_parameters_are_read_only() -> None:
    task = TaskRequest(goal="g", parameters={"a": {"b": [1]}})
    with pytest.raises(TypeError):
        task.parameters["a"] = float("nan")
    nested = task.parameters["a"]
    assert isinstance(nested, dict)
    with pytest.raises(TypeError):
        nested["b"].append(2)
    assert TaskRequest.model_validate_json(task.model_dump_json()) == task
