from __future__ import annotations

from uuid import uuid4

import pytest

from grounded.models import (
    ActionType,
    AgentAction,
    ArtifactRef,
    AssertionType,
    ElementTarget,
    Observation,
    PostCondition,
)


@pytest.fixture
def postcondition() -> PostCondition:
    return PostCondition(
        assertion_type=AssertionType.URL_MATCH,
        description="URL is the dashboard",
        expected={"url": "https://example.test/dashboard"},
    )


@pytest.fixture
def observation() -> Observation:
    return Observation(
        session_id=uuid4(),
        source="test-fixture",
        url="https://example.test/",
        screenshot=ArtifactRef(uri="artifact://screens/1.png", content_type="image/png"),
    )


@pytest.fixture
def click_action(observation: Observation, postcondition: PostCondition) -> AgentAction:
    return AgentAction(
        observation_id=observation.observation_id,
        action_type=ActionType.CLICK,
        target=ElementTarget(role="button", name="Submit"),
        postconditions=[postcondition],
    )
