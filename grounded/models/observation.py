"""Observation contracts.

Large payloads (screenshots, DOM and accessibility snapshots) are stored
elsewhere and referenced through ``ArtifactRef``; they are never inlined.
"""

from __future__ import annotations

from typing import Annotated, Self
from urllib.parse import unquote, urlsplit
from uuid import UUID

from pydantic import AfterValidator, Field, StrictBool, model_validator

from grounded.models.base import (
    MAX_IDENT,
    MAX_TEXT,
    FiniteFloat,
    Frozen,
    FrozenDict,
    FrozenList,
    GroundedModel,
    NonBlankStr,
    UTCDatetime,
    new_id,
    utc_now,
)

ALLOWED_ARTIFACT_SCHEMES = frozenset({"artifact", "s3", "gs", "https"})
MAX_URI = 2_048
MAX_ELEMENTS = 10_000


def _validate_artifact_uri(value: str) -> str:
    """Require an allowed scheme and no path traversal. Local file paths are not allowed."""
    if "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("artifact uri contains forbidden characters")
    try:
        parts = urlsplit(value)
    except ValueError:
        # The original message can quote credentials from the uri.
        raise ValueError("artifact uri is malformed") from None
    if parts.scheme.lower() not in ALLOWED_ARTIFACT_SCHEMES:
        allowed = ", ".join(sorted(ALLOWED_ARTIFACT_SCHEMES))
        raise ValueError(f"artifact uri scheme must be one of: {allowed}")
    if parts.scheme.lower() == "artifact":
        if not (parts.netloc or parts.path.strip("/")):
            raise ValueError("artifact uri must identify an artifact")
    elif not parts.hostname:
        raise ValueError("artifact uri requires a host")
    segments = unquote(parts.path).replace("\\", "/").split("/")
    if ".." in segments:
        raise ValueError("artifact uri must not contain '..' path segments")
    return value


ArtifactUri = Annotated[NonBlankStr, AfterValidator(_validate_artifact_uri)]


class ArtifactRef(GroundedModel):
    """Reference to an externally stored artifact."""

    uri: ArtifactUri = Field(max_length=MAX_URI)
    content_type: NonBlankStr | None = None
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class BoundingBox(GroundedModel):
    """Element geometry in CSS pixels, origin at the viewport's top-left."""

    x: FiniteFloat
    y: FiniteFloat
    width: FiniteFloat = Field(gt=0)
    height: FiniteFloat = Field(gt=0)


class UIElement(GroundedModel):
    """An element seen in an observation."""

    element_id: NonBlankStr = Field(max_length=MAX_IDENT)
    role: NonBlankStr | None = None
    name: NonBlankStr | None = Field(default=None, max_length=MAX_IDENT)
    text: str | None = Field(default=None, max_length=MAX_TEXT)
    bounding_box: BoundingBox | None = None
    visible: StrictBool = True
    enabled: StrictBool = True
    attributes: Frozen[dict[str, str]] = Field(default_factory=FrozenDict)


class Observation(GroundedModel):
    """A point-in-time view of an environment, with provenance."""

    observation_id: UUID = Field(default_factory=new_id)
    session_id: UUID
    captured_at: UTCDatetime = Field(default_factory=utc_now)
    source: NonBlankStr
    url: NonBlankStr | None = None
    title: str | None = None
    screenshot: ArtifactRef | None = None
    dom_snapshot: ArtifactRef | None = None
    accessibility_snapshot: ArtifactRef | None = None
    elements: Frozen[list[UIElement]] = Field(default_factory=FrozenList, max_length=MAX_ELEMENTS)

    @model_validator(mode="after")
    def _check_content(self) -> Self:
        ids = [element.element_id for element in self.elements]
        if len(ids) != len(set(ids)):
            raise ValueError("element ids must be unique within an observation")
        has_content = bool(
            self.screenshot or self.dom_snapshot or self.accessibility_snapshot or self.elements
        )
        if not has_content:
            raise ValueError("observation must contain at least one artifact or element")
        return self
