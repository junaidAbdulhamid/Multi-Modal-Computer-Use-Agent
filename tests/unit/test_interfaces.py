from __future__ import annotations

from uuid import UUID, uuid4

from grounded.interfaces import ActionExecutor, Environment, Verifier
from grounded.models import (
    ActionExecutionStatus,
    ActionResult,
    AgentAction,
    ArtifactRef,
    AssertionResult,
    Observation,
    VerificationResult,
    VerificationStatus,
)
from grounded.models.base import utc_now


class FakeEnvironment:
    def __init__(self) -> None:
        self._session_id = uuid4()
        self.closed = False

    @property
    def session_id(self) -> UUID:
        return self._session_id

    async def observe(self) -> Observation:
        return Observation(
            session_id=self._session_id,
            source="fake",
            screenshot=ArtifactRef(uri="artifact://mem/1"),
        )

    async def close(self) -> None:
        self.closed = True


class FakeExecutor:
    async def execute(self, action: AgentAction) -> ActionResult:
        now = utc_now()
        return ActionResult(
            action_id=action.action_id,
            status=ActionExecutionStatus.SUCCEEDED,
            started_at=now,
            finished_at=now,
        )


class FakeVerifier:
    """Reports INCONCLUSIVE: execution success alone proves nothing."""

    async def verify(
        self,
        action: AgentAction,
        result: ActionResult,
        before: Observation,
        after: Observation,
    ) -> VerificationResult:
        assertions = [
            AssertionResult(
                postcondition_id=p.postcondition_id, status=VerificationStatus.INCONCLUSIVE
            )
            for p in action.postconditions
        ]
        return VerificationResult(
            action_id=action.action_id,
            status=VerificationStatus.INCONCLUSIVE,
            assertion_results=assertions,
        )


class NotAnExecutor:
    def run(self) -> None: ...


async def test_fake_environment_satisfies_protocol() -> None:
    env: Environment = FakeEnvironment()
    assert isinstance(env, Environment)
    observation = await env.observe()
    assert observation.session_id == env.session_id
    await env.close()
    assert isinstance(env, FakeEnvironment) and env.closed


async def test_fake_executor_returns_result_without_claiming_task_success(
    click_action: AgentAction,
) -> None:
    executor: ActionExecutor = FakeExecutor()
    assert isinstance(executor, ActionExecutor)
    result = await executor.execute(click_action)
    assert result.status is ActionExecutionStatus.SUCCEEDED
    assert result.action_id == click_action.action_id


async def test_fake_verifier_is_independent_of_execution_success(
    click_action: AgentAction, observation: Observation
) -> None:
    executor, verifier = FakeExecutor(), FakeVerifier()
    assert isinstance(verifier, Verifier)
    result = await executor.execute(click_action)
    verdict = await verifier.verify(click_action, result, observation, observation)
    assert result.status is ActionExecutionStatus.SUCCEEDED
    assert verdict.status is VerificationStatus.INCONCLUSIVE


def test_non_conforming_object_rejected() -> None:
    assert not isinstance(NotAnExecutor(), ActionExecutor)
