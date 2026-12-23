from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import (
    ActionType,
    AgentAction,
    AssertionType,
    ElementTarget,
    PostCondition,
    SideEffectType,
)

TARGET = ElementTarget(selector="#go")


def make(postconditions: list[PostCondition], **overrides: Any) -> AgentAction:
    fields: dict[str, Any] = {
        "observation_id": uuid4(),
        "action_type": ActionType.CLICK,
        "target": TARGET,
        "postconditions": postconditions,
    }
    fields.update(overrides)
    return AgentAction(**fields)


def test_valid_click_defaults_to_unknown_side_effect(click_action: AgentAction) -> None:
    assert click_action.side_effect is SideEffectType.UNKNOWN


@pytest.mark.parametrize(
    ("action_type", "needs_target", "needs_value"),
    [
        (ActionType.CLICK, True, False),
        (ActionType.TYPE, True, True),
        (ActionType.SELECT, True, True),
        (ActionType.DOWNLOAD, True, False),
        (ActionType.NAVIGATE, False, True),
        (ActionType.KEYBOARD_PRESS, False, True),
    ],
)
def test_target_and_value_requirements(
    postcondition: PostCondition,
    action_type: ActionType,
    needs_target: bool,
    needs_value: bool,
) -> None:
    value = "https://example.test/" if action_type is ActionType.NAVIGATE else "v"
    valid = make(
        [postcondition],
        action_type=action_type,
        target=TARGET if needs_target else None,
        value=value if needs_value else None,
    )
    assert valid.action_type is action_type

    if needs_target:
        with pytest.raises(ValidationError, match="element target"):
            make([postcondition], action_type=action_type, target=None, value=value)
    if needs_value:
        with pytest.raises(ValidationError, match="requires a value"):
            make([postcondition], action_type=action_type, target=TARGET, value=None)
        with pytest.raises(ValidationError, match="requires a value"):
            make([postcondition], action_type=action_type, target=TARGET, value="")


def test_postconditions_required() -> None:
    with pytest.raises(ValidationError):
        make([])


def test_at_least_one_required_postcondition(postcondition: PostCondition) -> None:
    optional = postcondition.model_copy(update={"required": False, "postcondition_id": uuid4()})
    with pytest.raises(ValidationError, match="required postcondition"):
        make([optional])
    assert make([optional, postcondition]).postconditions[1].required


def test_observation_reference_required(postcondition: PostCondition) -> None:
    with pytest.raises(ValidationError):
        AgentAction(  # type: ignore[call-arg]
            action_type=ActionType.CLICK, target=TARGET, postconditions=[postcondition]
        )


def test_unknown_action_field_rejected(postcondition: PostCondition) -> None:
    with pytest.raises(ValidationError):
        make([postcondition], python_code="os.system('x')")


def test_unknown_action_type_rejected(postcondition: PostCondition) -> None:
    with pytest.raises(ValidationError):
        make([postcondition], action_type="eval")


def test_assignment_revalidates_action(click_action: AgentAction) -> None:
    with pytest.raises(ValidationError):
        click_action.target = None  # type: ignore[misc]
    with pytest.raises(ValidationError):
        click_action.postconditions = []  # type: ignore[misc]


def test_explicit_side_effect_is_a_declaration(postcondition: PostCondition) -> None:
    action = make([postcondition], side_effect=SideEffectType.EXTERNAL)
    assert action.side_effect is SideEffectType.EXTERNAL


@pytest.mark.parametrize("empty", [{}, {"name": ""}, {"name": "   ", "role": "\t"}])
def test_empty_element_target_rejected(empty: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="identifier"):
        ElementTarget(**empty)


def test_element_target_strips_and_accepts_single_identifier() -> None:
    target = ElementTarget(name="  Save ", role=" ")
    assert target.name == "Save"
    assert target.role is None


def test_element_target_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        ElementTarget(name="x", xpath="//a")  # type: ignore[call-arg]


def test_action_round_trip(click_action: AgentAction) -> None:
    assert AgentAction.model_validate_json(click_action.model_dump_json()) == click_action
    assert AgentAction.model_validate(click_action.model_dump(mode="json")) == click_action


def test_postcondition_rejects_trivial_content() -> None:
    with pytest.raises(ValidationError):
        PostCondition(assertion_type=AssertionType.URL_MATCH, description="x", expected={})
    with pytest.raises(ValidationError):
        PostCondition(assertion_type=AssertionType.URL_MATCH, description=" ", expected={"a": 1})


def test_action_ids_unique(postcondition: PostCondition) -> None:
    assert make([postcondition]).action_id != make([postcondition]).action_id
