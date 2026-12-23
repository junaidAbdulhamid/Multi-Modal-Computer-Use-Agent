from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    ActionExecutionStatus,
    ActionResult,
    AssertionResult,
    AssertionType,
    VerificationResult,
    VerificationStatus,
)

PASSED = VerificationStatus.PASSED
FAILED = VerificationStatus.FAILED
INCONCLUSIVE = VerificationStatus.INCONCLUSIVE


def assertion(status: VerificationStatus) -> AssertionResult:
    return AssertionResult(postcondition_id=uuid4(), status=status, observation_id=uuid4())


def test_three_distinct_statuses_with_stable_values() -> None:
    assert {s.value for s in VerificationStatus} == {"passed", "failed", "inconclusive"}
    assert len(VerificationStatus) == 3


def test_all_assertion_categories_present() -> None:
    assert {a.value for a in AssertionType} == {
        "url_match",
        "element_visible",
        "element_absent",
        "input_value",
        "downloaded_file",
        "network_response",
        "state_change",
        "visual_match",
    }


@pytest.mark.parametrize(
    ("results", "status"),
    [
        ([PASSED], PASSED),
        ([PASSED, PASSED], PASSED),
        ([PASSED, FAILED], FAILED),
        ([INCONCLUSIVE, FAILED], FAILED),
        ([PASSED, INCONCLUSIVE], INCONCLUSIVE),
        ([INCONCLUSIVE], INCONCLUSIVE),
        ([], INCONCLUSIVE),
    ],
)
def test_consistent_aggregate_status(
    results: list[VerificationStatus], status: VerificationStatus
) -> None:
    result = VerificationResult(
        action_id=uuid4(),
        status=status,
        assertion_results=[assertion(s) for s in results],
    )
    assert result.status is status


@pytest.mark.parametrize(
    ("results", "claimed"),
    [
        ([], PASSED),  # missing evidence must not verify
        ([PASSED, INCONCLUSIVE], PASSED),
        ([PASSED, FAILED], PASSED),
        ([PASSED, FAILED], INCONCLUSIVE),
        ([PASSED], FAILED),
        ([], FAILED),
    ],
)
def test_inconsistent_aggregate_status_rejected(
    results: list[VerificationStatus], claimed: VerificationStatus
) -> None:
    with pytest.raises(ValidationError, match="inconsistent"):
        VerificationResult(
            action_id=uuid4(),
            status=claimed,
            assertion_results=[assertion(s) for s in results],
        )


def test_status_cannot_be_flipped_to_passed_by_assignment() -> None:
    result = VerificationResult(
        action_id=uuid4(), status=FAILED, assertion_results=[assertion(FAILED)]
    )
    with pytest.raises(ValidationError):
        result.status = PASSED  # type: ignore[misc]


def test_verification_round_trip_preserves_status() -> None:
    result = VerificationResult(
        action_id=uuid4(), status=PASSED, assertion_results=[assertion(PASSED)]
    )
    dumped = result.model_dump(mode="json")
    assert dumped["status"] == "passed"
    assert VerificationResult.model_validate_json(result.model_dump_json()) == result


def test_unknown_status_rejected() -> None:
    with pytest.raises(ValidationError):
        AssertionResult(postcondition_id=uuid4(), status="maybe")  # type: ignore[arg-type]


def test_action_result_is_separate_from_verification() -> None:
    assert "status" in ActionResult.model_fields
    assert ActionResult.model_fields["status"].annotation is ActionExecutionStatus
    assert not hasattr(ActionExecutionStatus, "PASSED")


def _times() -> tuple[datetime, datetime]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return start, start + timedelta(seconds=1)


def test_action_result_success() -> None:
    start, end = _times()
    result = ActionResult(
        action_id=uuid4(), status=ActionExecutionStatus.SUCCEEDED, started_at=start, finished_at=end
    )
    assert result.attempt == 1
    assert ActionResult.model_validate_json(result.model_dump_json()) == result


def test_action_result_failure_requires_error() -> None:
    start, end = _times()
    with pytest.raises(ValidationError, match="error"):
        ActionResult(
            action_id=uuid4(),
            status=ActionExecutionStatus.TIMED_OUT,
            started_at=start,
            finished_at=end,
        )
    ok = ActionResult(
        action_id=uuid4(),
        status=ActionExecutionStatus.FAILED,
        started_at=start,
        finished_at=end,
        error="boom",
    )
    assert ok.error == "boom"


def test_action_result_time_and_attempt_boundaries() -> None:
    start, end = _times()
    with pytest.raises(ValidationError, match="finished_at"):
        ActionResult(
            action_id=uuid4(),
            status=ActionExecutionStatus.SUCCEEDED,
            started_at=end,
            finished_at=start,
        )
    with pytest.raises(ValidationError):
        ActionResult(
            action_id=uuid4(),
            status=ActionExecutionStatus.SUCCEEDED,
            started_at=start,
            finished_at=start,
            attempt=0,
        )
    same = ActionResult(
        action_id=uuid4(),
        status=ActionExecutionStatus.SUCCEEDED,
        started_at=start,
        finished_at=start,
    )
    assert same.started_at == same.finished_at
