"""The single check for "may this action be treated as verified?".

It binds a verification result to the action, the execution attempt and a fresh
observation from the same session as the one the action was planned on. Every
required assertion must cite that fresh observation. Timestamps must follow the order
before, action, after, assertion, verification.

A failed or timed-out ``ActionResult`` can still verify, because the outcome is judged
from evidence and not from what the executor reported. A refused one cannot: its
``error_category`` guarantees nothing was dispatched, so the action caused no outcome.

It does not evaluate assertions or inspect artifact contents, and it assumes the
executor, observer and verifier clocks agree.
"""

from __future__ import annotations

from grounded.models.action import AgentAction, verification_coverage_errors
from grounded.models.execution import ActionResult
from grounded.models.observation import Observation
from grounded.models.verification import VerificationResult, VerificationStatus


def verification_errors(
    action: AgentAction,
    action_result: ActionResult,
    before: Observation,
    after: Observation,
    result: VerificationResult,
) -> list[str]:
    """Return every reason ``result`` does not verify this attempt. Empty means verified."""
    errors = verification_coverage_errors(action, result)
    if result.status is not VerificationStatus.PASSED:
        errors.append(f"verification status is {result.status.value}, not passed")
    if action_result.action_id != action.action_id:
        errors.append("action result belongs to a different action")
    if action_result.execution_id is None or result.execution_id != action_result.execution_id:
        errors.append("verification is not bound to this execution")
    if action_result.error_category is not None:
        errors.append("action was refused before dispatch")
    if result.attempt != action_result.attempt:
        errors.append("verification is for a different attempt")
    if before.observation_id != action.observation_id:
        errors.append("before observation is not the one the action was planned on")
    if after.session_id != before.session_id:
        errors.append("after observation belongs to a different session")
    if before.captured_at > action_result.started_at:
        errors.append("before observation was captured after the action started")
    finished = action_result.finished_at
    if after.observation_id == action.observation_id or after.captured_at < finished:
        errors.append("after observation was not captured after the action")
    if result.verified_at < finished:
        errors.append("verification predates the end of the action")
    for assertion in result.assertion_results:
        if not assertion.required:
            continue
        if assertion.observation_id != after.observation_id:
            errors.append("required assertion does not cite the after observation")
        if assertion.evaluated_at < finished:
            errors.append("required assertion was evaluated before the action finished")
        if assertion.evaluated_at < after.captured_at:
            errors.append("required assertion was evaluated before the after observation")
        if result.verified_at < assertion.evaluated_at:
            errors.append("verification predates a required assertion")
    return errors


def is_verified(
    action: AgentAction,
    action_result: ActionResult,
    before: Observation,
    after: Observation,
    result: VerificationResult,
) -> bool:
    """True only when ``verification_errors`` finds nothing."""
    return not verification_errors(action, action_result, before, after, result)
