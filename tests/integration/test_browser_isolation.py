"""Scoped session isolation in real headless Chromium, using a loopback site."""

import asyncio
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest

from grounded.browser import (
    BrowserConfig,
    BrowserManager,
    BrowserSession,
    BrowserSessionConfig,
    ScopedSessionProvider,
    SessionCapacityError,
    SessionIsolationConfig,
    UnauthorizedStorageStateError,
)
from grounded.errors import SessionUnavailableError, UnauthorizedSessionError
from grounded.models import ExecutionScope, SessionOwner
from tests.contracts.session_provider_contract import SessionProviderContract, new_owner

pytestmark = pytest.mark.integration

LOG_IN = "() => { document.cookie = 'auth=secret'; localStorage.setItem('token', 'secret'); }"
READ_STATE = "() => [document.cookie, localStorage.getItem('token')]"
LOGGED_IN, EMPTY = ["auth=secret", "secret"], ["", None]


@pytest.fixture
async def manager() -> AsyncIterator[BrowserManager]:
    async with BrowserManager(BrowserConfig(max_sessions=3)) as manager:
        yield manager


@pytest.fixture
def provider(manager: BrowserManager) -> ScopedSessionProvider:
    return ScopedSessionProvider(manager)


async def visit(provider: ScopedSessionProvider, scope: ExecutionScope, url: str) -> BrowserSession:
    session = await provider.get_session(scope)
    await session.page.goto(url)
    return session


class Harness:
    def __init__(self, provider: ScopedSessionProvider) -> None:
        self.provider = provider

    async def allocate(self, owner: SessionOwner) -> ExecutionScope:
        return await self.provider.open_session(owner)

    async def release(self, scope: ExecutionScope) -> None:
        await self.provider.close_session(scope)

    async def break_session(self, session: BrowserSession) -> None:
        await session.page.close()


class TestScopedSessionProviderInChromium(SessionProviderContract):
    @pytest.fixture
    def harness(self, provider: ScopedSessionProvider) -> Harness:
        return Harness(provider)


async def test_same_origin_state_is_isolated_between_executions(
    provider: ScopedSessionProvider, fixture_site: str
) -> None:
    url = f"{fixture_site}/next.html"
    owner = new_owner()
    first_scope = await provider.open_session(owner)
    # Same tenant and task: a different execution alone must be enough to isolate.
    second_scope = await provider.open_session(owner.model_copy(update={"execution_id": uuid4()}))
    first = await visit(provider, first_scope, url)
    second = await visit(provider, second_scope, url)
    await first.page.evaluate(LOG_IN)
    await second.page.reload()
    assert await first.page.evaluate(READ_STATE) == LOGGED_IN
    assert await second.page.evaluate(READ_STATE) == EMPTY

    # State does not survive release, even for the same owner.
    await provider.close_session(first_scope)
    again = await visit(provider, await provider.open_session(owner), url)
    assert await again.page.evaluate(READ_STATE) == EMPTY


async def test_authentication_state_moves_only_within_a_tenant(
    provider: ScopedSessionProvider, fixture_site: str
) -> None:
    url = f"{fixture_site}/next.html"
    owner = new_owner()
    source_scope = await provider.open_session(owner)
    source = await visit(provider, source_scope, url)
    await source.page.evaluate(LOG_IN)
    state = await provider.export_storage_state(source_scope)

    with pytest.raises(UnauthorizedStorageStateError):
        await provider.open_session(new_owner(), storage_state=state)
    sibling = owner.model_copy(update={"execution_id": uuid4()})
    imported = await visit(provider, await provider.open_session(sibling, storage_state=state), url)
    assert await imported.page.evaluate(READ_STATE) == LOGGED_IN

    # It is a copy: later changes do not flow back.
    await imported.page.evaluate("localStorage.setItem('token', 'changed')")
    assert await source.page.evaluate(READ_STATE) == LOGGED_IN


async def test_permissions_are_denied_not_prompted(
    provider: ScopedSessionProvider, fixture_site: str
) -> None:
    scope = await provider.open_session(new_owner())
    session = await visit(provider, scope, f"{fixture_site}/next.html")
    states = await session.page.evaluate(
        """names => Promise.all(names.map(
            async name => (await navigator.permissions.query({name})).state))""",
        ["geolocation", "notifications", "camera", "microphone", "clipboard-read"],
    )
    assert states == ["denied"] * 5


async def test_page_limit_closes_extra_tabs_only(
    provider: ScopedSessionProvider, fixture_site: str
) -> None:
    scope = await provider.open_session(new_owner(), BrowserSessionConfig(max_pages=3))
    session = await visit(provider, scope, f"{fixture_site}/next.html")
    opened: list[object] = []
    session.context.on("page", lambda page: opened.append(page))
    await session.page.evaluate("for (let i = 0; i < 30; i++) window.open('/next.html'); 0")
    async with asyncio.timeout(10):
        while len(opened) < 30 or len(session.context.pages) > 3:
            await asyncio.sleep(0.02)
    assert len(session.context.pages) == 3
    assert not session.page.is_closed()
    await provider.get_session(scope)


async def test_expiry_closes_the_context_and_frees_capacity() -> None:
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        provider = ScopedSessionProvider(manager, SessionIsolationConfig(session_lifetime_ms=500))
        scope = await provider.open_session(new_owner())
        session = await provider.get_session(scope)
        with pytest.raises(SessionCapacityError):
            await provider.open_session(new_owner())
        async with asyncio.timeout(10):
            while not session.closed:
                await asyncio.sleep(0.02)
        assert session.page.is_closed()
        with pytest.raises(SessionUnavailableError):
            await provider.get_session(scope)
        await provider.open_session(new_owner())


async def test_disconnected_browser_can_be_released_and_replaced(manager: BrowserManager) -> None:
    provider = ScopedSessionProvider(manager)
    owner = new_owner()
    scope = await provider.open_session(owner)
    session = await provider.get_session(scope)
    browser = session.context.browser
    assert browser is not None
    await browser.close()
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(scope)
    await manager.shutdown()
    await manager.start()
    # A restart does not revive the old session or its ownership rules.
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(scope)
    await provider.close_session(scope)
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope)
    await provider.get_session(await provider.open_session(owner))
