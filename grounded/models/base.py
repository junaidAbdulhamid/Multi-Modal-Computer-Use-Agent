"""Common base model and shared field helpers for all Grounded contracts."""

from __future__ import annotations

import math
from collections.abc import Mapping
from copy import deepcopy
from datetime import UTC, datetime
from typing import Annotated, Any, NoReturn, Self, TypeVar
from uuid import UUID, uuid4

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    Strict,
    ValidationError,
)


def _blocked(self: object, *args: object, **kwargs: object) -> NoReturn:
    raise TypeError("contract data is read-only; build a new model with model_copy(update=...)")


class FrozenList(list[Any]):
    """A list that rejects in-place mutation. Compares equal to a plain list."""

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _blocked
    append = extend = insert = pop = remove = clear = sort = reverse = _blocked

    def __reduce__(self) -> tuple[type[FrozenList], tuple[list[Any]]]:
        return (FrozenList, (list(self),))


class FrozenDict(dict[str, Any]):
    """A dict that rejects in-place mutation. Compares equal to a plain dict."""

    __setitem__ = __delitem__ = __ior__ = _blocked
    pop = popitem = clear = update = setdefault = _blocked

    def __reduce__(self) -> tuple[type[FrozenDict], tuple[dict[str, Any]]]:
        return (FrozenDict, (dict(self),))


def freeze(value: Any) -> Any:
    """Recursively make lists and dicts read-only."""
    if isinstance(value, dict):
        return FrozenDict({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return FrozenList(freeze(item) for item in value)
    return value


_T = TypeVar("_T")

# A list or dict field that cannot be mutated after validation.
Frozen = Annotated[_T, AfterValidator(freeze)]


class GroundedModel(BaseModel):
    """Base for all contracts: immutable, and unknown fields are rejected.

    Immutability stops a validated model being edited into an invalid one. Collection
    fields must be declared ``Frozen[...]`` to get the same protection.
    """

    model_config = ConfigDict(
        extra="forbid", validate_assignment=True, frozen=True, hide_input_in_errors=True
    )

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """Copy with full validation, so ``update`` cannot bypass model invariants."""
        data: dict[str, Any] = {name: getattr(self, name) for name in type(self).model_fields}
        if deep:
            data = deepcopy(data)
        if update:
            data.update(update)
        return type(self).model_validate(data)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""
    return datetime.now(UTC)


def new_id() -> UUID:
    """Return a fresh random UUID (safe default factory for identifiers)."""
    return uuid4()


def safe_validation_errors(error: ValidationError) -> list[dict[str, Any]]:
    """Error details safe to log: rejected input and context are removed.

    ``error.errors()`` and ``error.json()`` still carry the raw input, which may hold
    secrets. Log this instead.
    """
    return [
        dict(item)
        for item in error.errors(include_url=False, include_context=False, include_input=False)
    ]


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError as exc:
        raise ValueError("timestamp is out of range for UTC") from exc


# Timezone-aware timestamp, normalized to UTC. Naive datetimes are rejected.
UTCDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]


MAX_TEXT = 10_000
MAX_IDENT = 2_000


def _has_control_chars(value: str) -> bool:
    return any((ord(c) < 32 and c not in "\t\n\r") or ord(c) == 127 for c in value)


def _require_nonblank(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    if _has_control_chars(stripped):
        raise ValueError("must not contain control characters")
    return stripped


# Finite float that rejects strings and other lax coercions.
FiniteFloat = Annotated[float, Strict(), Field(allow_inf_nan=False)]

# Non-empty string with surrounding whitespace removed.
NonBlankStr = Annotated[str, AfterValidator(_require_nonblank), Field(min_length=1)]


def reject_non_finite(value: object) -> None:
    """Raise ValueError if a JSON-like value contains NaN or infinity."""
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite numbers are not allowed")
    if isinstance(value, dict):
        for item in value.values():
            reject_non_finite(item)
    elif isinstance(value, list):
        for item in value:
            reject_non_finite(item)
