from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from grounded.models import ArtifactRef, BoundingBox, Observation, UIElement

SHA = "a" * 64


def test_valid_observation_round_trip(observation: Observation) -> None:
    restored = Observation.model_validate_json(observation.model_dump_json())
    assert restored == observation


def test_observation_uses_artifact_references_not_inline_payloads() -> None:
    obs = Observation(
        session_id=uuid4(),
        source="dom+a11y",
        dom_snapshot=ArtifactRef(uri="s3://bucket/dom.html", sha256=SHA),
        accessibility_snapshot=ArtifactRef(uri="s3://bucket/a11y.json"),
    )
    dumped = obs.model_dump(mode="json")
    assert dumped["dom_snapshot"]["uri"] == "s3://bucket/dom.html"
    assert dumped["screenshot"] is None


def test_observation_requires_some_content() -> None:
    with pytest.raises(ValidationError, match="at least one"):
        Observation(session_id=uuid4(), source="empty")


def test_observation_with_elements_only_is_valid() -> None:
    obs = Observation(session_id=uuid4(), source="x", elements=[UIElement(element_id="e1")])
    assert obs.elements[0].visible is True


def test_duplicate_element_ids_rejected() -> None:
    with pytest.raises(ValidationError, match="unique"):
        Observation(
            session_id=uuid4(),
            source="x",
            elements=[UIElement(element_id="e1"), UIElement(element_id="e1")],
        )


def test_observation_requires_source_and_session() -> None:
    with pytest.raises(ValidationError):
        Observation(source="x", screenshot=ArtifactRef(uri="a"))  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Observation(session_id=uuid4(), source=" ", screenshot=ArtifactRef(uri="a"))


def test_naive_capture_time_rejected() -> None:
    with pytest.raises(ValidationError):
        Observation(
            session_id=uuid4(),
            source="x",
            screenshot=ArtifactRef(uri="a"),
            captured_at=datetime(2026, 1, 1),
        )


def test_unknown_field_rejected_on_observation() -> None:
    with pytest.raises(ValidationError):
        Observation(
            session_id=uuid4(),
            source="x",
            screenshot=ArtifactRef(uri="a"),
            screenshot_base64="AAAA",  # type: ignore[call-arg]
        )


@pytest.mark.parametrize("uri", ["", "  "])
def test_artifact_ref_blank_uri_rejected(uri: str) -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(uri=uri)


@pytest.mark.parametrize("digest", ["abc", "G" * 64, "A" * 64, "a" * 65])
def test_artifact_ref_bad_digest_rejected(digest: str) -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(uri="a", sha256=digest)


@pytest.mark.parametrize(("width", "height"), [(0, 1), (1, 0), (-1, 5), (5, -1)])
def test_bounding_box_requires_positive_size(width: float, height: float) -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x=0, y=0, width=width, height=height)


def test_bounding_box_allows_negative_origin() -> None:
    assert BoundingBox(x=-5, y=-5, width=1, height=1).x == -5


def test_ui_element_blank_id_rejected() -> None:
    with pytest.raises(ValidationError):
        UIElement(element_id=" ")
