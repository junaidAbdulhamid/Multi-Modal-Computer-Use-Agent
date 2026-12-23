from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from grounded.browser import BrowserSession, ResolvedTarget
from grounded.errors import AmbiguousTargetError, InvalidTargetError, TargetNotFoundError
from grounded.models import ElementTarget


class FakeTargetResolver:
    """Resolves only targets the test registered, each to a CSS selector."""

    def __init__(self, selectors: Mapping[ElementTarget, str]) -> None:
        self._selectors = dict(selectors)
        self.calls: list[tuple[UUID, ElementTarget, UUID]] = []

    async def resolve(
        self,
        session: BrowserSession,
        target: ElementTarget,
        *,
        observation_id: UUID,
        require_present: bool = True,
    ) -> ResolvedTarget:
        self.calls.append((session.session_id, target, observation_id))
        selector = self._selectors.get(target)
        if selector is None:
            raise InvalidTargetError("target is not registered with the fake resolver")
        locator = session.page.locator(selector)
        count = await locator.count()
        if count > 1:
            raise AmbiguousTargetError(f"target matches {count} elements")
        if count == 0 and require_present:
            raise TargetNotFoundError("target matches no element")
        return ResolvedTarget(locator=locator)
