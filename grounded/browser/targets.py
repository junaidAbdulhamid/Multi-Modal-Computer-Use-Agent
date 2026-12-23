"""Minimal target resolution for action execution.

This is not semantic grounding: it matches explicit identifiers only.

A target uses exactly one strategy:

- ``selector`` alone
- ``role``, optionally with ``name`` (exact accessible name)
- ``text`` alone (exact)

Any other combination, including ``element_id`` (which needs an observation
registry that does not exist yet), raises ``InvalidTargetError``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from uuid import UUID

from playwright.async_api import Locator

from grounded.browser.session import BrowserSession
from grounded.models.action import ElementTarget


@dataclass(frozen=True, slots=True)
class ResolvedTarget:
    """A locator on the session's initial page. Valid for the current action only."""

    locator: Locator


@runtime_checkable
class TargetResolver(Protocol):
    async def resolve(
        self,
        session: BrowserSession,
        target: ElementTarget,
        *,
        observation_id: UUID,
        require_present: bool = True,
    ) -> ResolvedTarget:
        """Resolve ``target`` on ``session.page`` without acting or waiting.

        More than one match raises ``AmbiguousTargetError``. No match raises
        ``TargetNotFoundError``, unless ``require_present`` is False (used by
        element waits). ``observation_id`` is lineage for future resolvers and is
        never invented.
        """
        ...
