from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from grounded.browser import BrowserSession, SessionProvider
from grounded.models import ExecutionScope, SessionOwner
from tests.contracts.session_provider_contract import SessionProviderContract
from tests.fakes.session_provider import FakeSessionProvider


class Harness:
    def __init__(self) -> None:
        self.provider = FakeSessionProvider()

    async def allocate(self, owner: SessionOwner) -> ExecutionScope:
        context = MagicMock()
        context.close = AsyncMock()
        page = MagicMock()
        page.is_closed.return_value = False
        return self.provider.register(owner, BrowserSession(context=context, page=page))

    async def release(self, scope: ExecutionScope) -> None:
        self.provider.release(scope.session_id)

    async def break_session(self, session: BrowserSession) -> None:
        await session.close()


class TestFakeSessionProvider(SessionProviderContract):
    @pytest.fixture
    def harness(self) -> Harness:
        return Harness()


def test_fake_satisfies_protocol() -> None:
    assert isinstance(FakeSessionProvider(), SessionProvider)
