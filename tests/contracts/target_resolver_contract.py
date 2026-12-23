"""Behavior every TargetResolver must have, run against ``actions.html``.

Subclass in a ``test_*.py`` file and override ``resolver`` if the implementation
needs setup. The targets below are the ones every resolver must handle.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from grounded.browser import BrowserSession, TargetResolver
from grounded.errors import AmbiguousTargetError, InvalidTargetError, TargetNotFoundError
from grounded.models import ElementTarget

UNIQUE = ElementTarget(role="button", name="Submit")
MISSING = ElementTarget(selector="#does-not-exist")
AMBIGUOUS = ElementTarget(role="button", name="Duplicate")
UNSUPPORTED = ElementTarget(element_id="e1")


class TargetResolverContract:
    @pytest.fixture
    async def page_session(
        self, browser_session: BrowserSession, fixture_site: str
    ) -> BrowserSession:
        await browser_session.page.goto(f"{fixture_site}/actions.html")
        return browser_session

    async def test_unique_target_resolves_without_acting(
        self, resolver: TargetResolver, page_session: BrowserSession
    ) -> None:
        resolved = await resolver.resolve(page_session, UNIQUE, observation_id=uuid4())
        assert await resolved.locator.get_attribute("id") == "submit"
        assert await page_session.page.locator("#status").inner_text() == "idle"

    async def test_missing_target(
        self, resolver: TargetResolver, page_session: BrowserSession
    ) -> None:
        with pytest.raises(TargetNotFoundError):
            await resolver.resolve(page_session, MISSING, observation_id=uuid4())

    async def test_missing_target_allowed_for_waits(
        self, resolver: TargetResolver, page_session: BrowserSession
    ) -> None:
        resolved = await resolver.resolve(
            page_session, MISSING, observation_id=uuid4(), require_present=False
        )
        assert await resolved.locator.count() == 0

    @pytest.mark.parametrize("require_present", [True, False])
    async def test_ambiguous_target(
        self, resolver: TargetResolver, page_session: BrowserSession, require_present: bool
    ) -> None:
        with pytest.raises(AmbiguousTargetError):
            await resolver.resolve(
                page_session, AMBIGUOUS, observation_id=uuid4(), require_present=require_present
            )

    async def test_unsupported_identifiers(
        self, resolver: TargetResolver, page_session: BrowserSession
    ) -> None:
        with pytest.raises(InvalidTargetError):
            await resolver.resolve(page_session, UNSUPPORTED, observation_id=uuid4())
