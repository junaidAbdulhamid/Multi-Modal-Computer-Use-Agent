"""Action contracts.

``side_effect`` is a declaration, not an enforced authorization policy.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, StrictInt, field_validator, model_validator

from grounded.models.base import (
    MAX_IDENT,
    MAX_TEXT,
    Frozen,
    GroundedModel,
    UTCDatetime,
    new_id,
    utc_now,
)
from grounded.models.verification import PostCondition, VerificationResult, VerificationStatus


class ActionType(StrEnum):
    """Kinds of actions an agent may propose."""

    CLICK = "click"
    TYPE = "type"
    SELECT = "select"
    DOWNLOAD = "download"
    NAVIGATE = "navigate"
    KEYBOARD_PRESS = "keyboard_press"
    SCROLL = "scroll"
    WAIT = "wait"


class SideEffectType(StrEnum):
    """Declared side-effect class. Defaults to the conservative UNKNOWN."""

    READ_ONLY = "read_only"
    STATE_CHANGING = "state_changing"
    EXTERNAL = "external"
    UNKNOWN = "unknown"


class ScrollDirection(StrEnum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


class ScrollParameters(GroundedModel):
    """Scroll by a distance in CSS pixels: the target element if given, else the viewport."""

    direction: ScrollDirection
    amount_px: StrictInt = Field(gt=0, le=100_000)


class WaitCondition(StrEnum):
    """Observable conditions only. There is deliberately no plain sleep."""

    ELEMENT_VISIBLE = "element_visible"
    ELEMENT_HIDDEN = "element_hidden"
    PAGE_LOADED = "page_loaded"


class WaitParameters(GroundedModel):
    condition: WaitCondition
    timeout_ms: StrictInt = Field(default=30_000, gt=0, le=300_000)


# W3C-style key names with optional modifiers, for example "Enter" or "Control+a".
_KEY_RE = re.compile(
    r"(?:(?:Control|Alt|Shift|Meta)\+){0,4}"
    r"(?:Enter|Tab|Escape|Backspace|Delete|Insert|Space|Arrow(?:Up|Down|Left|Right)"
    r"|Home|End|PageUp|PageDown|F(?:1[0-2]|[1-9])|[!-~])"
)


TARGET_REQUIRED = frozenset(
    {ActionType.CLICK, ActionType.TYPE, ActionType.SELECT, ActionType.DOWNLOAD}
)
VALUE_REQUIRED = frozenset(
    {ActionType.NAVIGATE, ActionType.TYPE, ActionType.SELECT, ActionType.KEYBOARD_PRESS}
)


# Schemes a NAVIGATE action may use. javascript:, data:, file: and similar are rejected.
ALLOWED_NAVIGATE_SCHEMES = frozenset({"http", "https", "about"})
_NON_BLANK_VALUE = frozenset({ActionType.NAVIGATE, ActionType.KEYBOARD_PRESS})
_PARAMETER_TYPES: dict[ActionType, type[GroundedModel]] = {
    ActionType.SCROLL: ScrollParameters,
    ActionType.WAIT: WaitParameters,
}


def _check_navigate_url(url: str) -> None:
    """Reject URLs that are unsafe or that parsers may read differently.

    This is not domain authorization; ``allowed_domains`` is not checked here.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        # The original message can quote credentials from the url.
        raise ValueError("navigate url is malformed") from None
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_NAVIGATE_SCHEMES:
        allowed = ", ".join(sorted(ALLOWED_NAVIGATE_SCHEMES))
        raise ValueError(f"navigate url scheme must be one of: {allowed}")
    if any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError("navigate url must not contain control characters")
    if "\\" in url:
        # Browsers treat a backslash as "/", urlsplit does not, so the hosts can differ.
        raise ValueError("navigate url must not contain backslashes")
    if scheme == "about":
        if url.strip().lower() != "about:blank":
            raise ValueError("the only allowed about: url is about:blank")
        return
    if not parts.hostname:
        raise ValueError("navigate url requires a host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("navigate url must not contain credentials")


class ElementTarget(GroundedModel):
    """Identifies an element. At least one nonempty identifier is required."""

    element_id: str | None = None
    role: str | None = None
    name: str | None = None
    selector: str | None = None
    text: str | None = None

    @field_validator("*", mode="after")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) > MAX_IDENT:
            raise ValueError(f"identifier exceeds {MAX_IDENT} characters")
        return stripped or None

    @model_validator(mode="after")
    def _require_identifier(self) -> Self:
        identifiers = (self.element_id, self.role, self.name, self.selector, self.text)
        if not any(identifiers):
            raise ValueError("element target needs at least one nonempty identifier")
        return self


class AgentAction(GroundedModel):
    """A proposed action. Proposals are untrusted until authorized by infrastructure."""

    action_id: UUID = Field(default_factory=new_id)
    observation_id: UUID
    action_type: ActionType
    target: ElementTarget | None = None
    value: str | None = Field(default=None, max_length=MAX_TEXT, repr=False)
    parameters: ScrollParameters | WaitParameters | None = None
    side_effect: SideEffectType = SideEffectType.UNKNOWN
    postconditions: Frozen[list[PostCondition]] = Field(min_length=1)
    rationale: str | None = Field(default=None, max_length=MAX_TEXT)
    created_at: UTCDatetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def _check_action(self) -> Self:
        if self.action_type in TARGET_REQUIRED and self.target is None:
            raise ValueError(f"{self.action_type.value} action requires an element target")
        if self.action_type in VALUE_REQUIRED and not self.value:
            raise ValueError(f"{self.action_type.value} action requires a value")
        blank_value = self.value is not None and not self.value.strip()
        if self.action_type in _NON_BLANK_VALUE and blank_value:
            raise ValueError(f"{self.action_type.value} action requires a nonblank value")
        if self.action_type is ActionType.NAVIGATE and self.value is not None:
            _check_navigate_url(self.value)
        self._check_parameters()
        ids = [condition.postcondition_id for condition in self.postconditions]
        if len(ids) != len(set(ids)):
            raise ValueError("postcondition ids must be unique within an action")
        if not any(condition.required for condition in self.postconditions):
            raise ValueError("action requires at least one required postcondition")
        return self

    def _check_parameters(self) -> None:
        """Reject missing, mismatched and stray inputs so none is silently ignored."""
        kind = self.action_type.value
        expected = _PARAMETER_TYPES.get(self.action_type)
        if expected is None and self.parameters is not None:
            raise ValueError(f"{kind} action does not take parameters")
        if expected is not None and not isinstance(self.parameters, expected):
            raise ValueError(f"{kind} action requires {expected.__name__}")
        if self.action_type not in VALUE_REQUIRED and self.value is not None:
            raise ValueError(f"{kind} action does not take a value")
        if self.action_type is ActionType.NAVIGATE and self.target is not None:
            raise ValueError("navigate action does not take an element target")
        if isinstance(self.parameters, WaitParameters):
            if self.parameters.condition is WaitCondition.PAGE_LOADED:
                if self.target is not None:
                    raise ValueError("page_loaded wait does not take an element target")
            elif self.target is None:
                raise ValueError("element wait requires an element target")
        if (
            self.action_type is ActionType.KEYBOARD_PRESS
            and self.value is not None
            and not _KEY_RE.fullmatch(self.value)
        ):
            raise ValueError("keyboard_press value must be a key name or chord")


def verification_coverage_errors(action: AgentAction, result: VerificationResult) -> list[str]:
    """Return reasons ``result`` cannot be trusted as verification of ``action``.

    ``VerificationResult`` validates only its own internal consistency. Verifier
    implementations must call this to confirm the result belongs to the action and
    that every required postcondition has a matching assertion. An empty list means
    the result covers the action; it does not by itself prove the outcome. A FAILED
    result can cover an action too: use ``is_verified`` to decide success.
    """
    errors: list[str] = []
    if result.action_id != action.action_id:
        errors.append("verification result belongs to a different action")
    conditions = {c.postcondition_id: c for c in action.postconditions}
    for assertion in result.assertion_results:
        condition = conditions.get(assertion.postcondition_id)
        if condition is None:
            errors.append(f"assertion for unknown postcondition {assertion.postcondition_id}")
        elif assertion.required is not condition.required:
            errors.append(f"assertion for {condition.postcondition_id} misstates 'required'")
    for condition in action.postconditions:
        if not condition.required:
            continue
        statuses = {
            a.status
            for a in result.assertion_results
            if a.postcondition_id == condition.postcondition_id
        }
        if not statuses:
            errors.append(f"required postcondition {condition.postcondition_id} not assessed")
        elif result.status is VerificationStatus.PASSED and statuses != {VerificationStatus.PASSED}:
            errors.append(f"required postcondition {condition.postcondition_id} did not pass")
    return errors
