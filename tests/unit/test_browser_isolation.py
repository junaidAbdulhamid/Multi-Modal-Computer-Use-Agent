"""Ownership, expiry and cleanup of scoped sessions, with Playwright mocked."""

import asyncio
import copy
import pickle
from collections.abc import AsyncIterator
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from playwright.async_api import Browser, BrowserContext, BrowserType, Error, Page, Playwright

from grounded.browser import (
    BrowserConfig,
    BrowserManager,
    BrowserSession,
    BrowserStorageState,
    BrowserUnresponsiveError,
    ScopedSessionProvider,
    SessionAllocationError,
    SessionAlreadyAllocatedError,
    SessionCapacityError,
    SessionCloseError,
    SessionIsolationConfig,
    SessionProvider,
    StorageStateError,
    UnauthorizedStorageStateError,
)
from grounded.errors import SessionUnavailableError, UnauthorizedSessionError
from grounded.models import ExecutionScope, SessionOwner
from tests.contracts.session_provider_contract import SessionProviderContract, new_owner

SECRET = "hunter2-SECRET"
STATE = {"cookies": [{"name": "auth", "value": SECRET}], "origins": []}


def make_context(**options: object) -> MagicMock:
    context = MagicMock(spec=BrowserContext)
    page = MagicMock(spec=Page)
    page.is_closed.return_value = False
    context.new_page.return_value = page
    context.storage_state.return_value = STATE
    return context


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    browser = MagicMock(spec=Browser)
    browser.is_connected.return_value = True
    browser.new_context.side_effect = make_context
    runtime = MagicMock(spec=Playwright)
    runtime.chromium = MagicMock(spec=BrowserType)
    runtime.chromium.launch.return_value = browser
    controller = MagicMock(start=AsyncMock(return_value=runtime))
    monkeypatch.setattr("grounded.browser.manager.async_playwright", lambda: controller)
    return browser


@pytest.fixture
async def manager(browser: MagicMock) -> AsyncIterator[BrowserManager]:
    manager = BrowserManager(BrowserConfig(max_sessions=2, lifecycle_timeout_ms=200))
    await manager.start()
    yield manager
    await manager.shutdown()


@pytest.fixture
def provider(manager: BrowserManager) -> ScopedSessionProvider:
    return ScopedSessionProvider(manager)


async def context_of(provider: ScopedSessionProvider, scope: ExecutionScope) -> MagicMock:
    return cast(MagicMock, (await provider.get_session(scope)).context)


class Gate:
    """Its ``call`` method blocks until the gate is opened."""

    def __init__(self, result: object = None) -> None:
        self.entered, self.opened, self.result = asyncio.Event(), asyncio.Event(), result

    async def call(self, *args: object, **kwargs: object) -> object:
        self.entered.set()
        await self.opened.wait()
        return self.result


async def cancel_at(gate: Gate, task: asyncio.Task[Any]) -> None:
    """Cancel ``task`` inside the gated call, then let the call finish."""
    await asyncio.wait_for(gate.entered.wait(), timeout=2)
    task.cancel()
    await asyncio.sleep(0)
    gate.opened.set()
    with pytest.raises(asyncio.CancelledError):
        await task


class Harness:
    def __init__(self, provider: ScopedSessionProvider) -> None:
        self.provider = provider

    async def allocate(self, owner: SessionOwner) -> ExecutionScope:
        return await self.provider.open_session(owner)

    async def release(self, scope: ExecutionScope) -> None:
        await self.provider.close_session(scope)

    async def break_session(self, session: BrowserSession) -> None:
        await session.close()


class TestScopedSessionProvider(SessionProviderContract):
    @pytest.fixture
    def harness(self, provider: ScopedSessionProvider) -> Harness:
        return Harness(provider)


def test_satisfies_protocol() -> None:
    assert isinstance(ScopedSessionProvider(BrowserManager()), SessionProvider)


# --- ownership -------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["tenant_id", "task_id", "execution_id"])
async def test_foreign_scope_cannot_close_or_export(
    provider: ScopedSessionProvider, field: str
) -> None:
    scope = await provider.open_session(new_owner())
    forged = scope.model_copy(update={"owner": scope.owner.model_copy(update={field: uuid4()})})
    context = await context_of(provider, scope)
    with pytest.raises(UnauthorizedSessionError):
        await provider.close_session(forged)
    with pytest.raises(UnauthorizedSessionError):
        await provider.export_storage_state(forged)
    context.close.assert_not_awaited()
    context.storage_state.assert_not_awaited()
    await provider.get_session(scope)


async def test_unknown_and_foreign_sessions_are_indistinguishable(
    provider: ScopedSessionProvider,
) -> None:
    scope = await provider.open_session(new_owner())
    messages = set()
    for probe in (
        scope.model_copy(update={"session_id": uuid4()}),
        scope.model_copy(update={"owner": new_owner()}),
    ):
        with pytest.raises(UnauthorizedSessionError) as caught:
            await provider.get_session(probe)
        messages.add(str(caught.value))
    assert len(messages) == 1


async def test_owner_has_one_session_until_release(provider: ScopedSessionProvider) -> None:
    owner = new_owner()
    results = await asyncio.gather(
        provider.open_session(owner), provider.open_session(owner), return_exceptions=True
    )
    scope = results[0]
    assert isinstance(scope, ExecutionScope)
    assert isinstance(results[1], SessionAlreadyAllocatedError)
    await (await provider.get_session(scope)).close()
    with pytest.raises(SessionAlreadyAllocatedError):
        await provider.open_session(owner)
    await provider.close_session(scope)
    with pytest.raises(UnauthorizedSessionError):
        await provider.close_session(scope)
    assert (await provider.open_session(owner)).session_id != scope.session_id


async def test_concurrent_owners_respect_capacity(provider: ScopedSessionProvider) -> None:
    owners = [new_owner() for _ in range(4)]
    results = await asyncio.gather(
        *(provider.open_session(owner) for owner in owners), return_exceptions=True
    )
    scopes = [x for x in results if isinstance(x, ExecutionScope)]
    assert len(scopes) == 2
    assert sum(isinstance(x, SessionCapacityError) for x in results) == 2
    contexts = [await context_of(provider, scope) for scope in scopes]
    assert contexts[0] is not contexts[1]
    await provider.close_session(scopes[0])
    await provider.open_session(owners[-1])


# --- failure and cancellation ----------------------------------------------------------


async def test_failed_allocation_leaves_no_ownership(
    provider: ScopedSessionProvider, browser: MagicMock
) -> None:
    owner, broken = new_owner(), make_context()
    broken.new_page.side_effect = Error("page failed")
    browser.new_context.side_effect = [broken, make_context()]
    with pytest.raises(SessionAllocationError):
        await provider.open_session(owner)
    broken.close.assert_awaited_once()
    await provider.open_session(owner)


async def test_cancelled_allocation_is_rolled_back(
    provider: ScopedSessionProvider, browser: MagicMock
) -> None:
    owner, context = new_owner(), make_context()
    gate = Gate(context.new_page.return_value)
    context.new_page.side_effect = gate.call
    browser.new_context.side_effect = [context, make_context(), make_context()]
    await cancel_at(gate, asyncio.create_task(provider.open_session(owner)))
    context.close.assert_awaited_once()
    await provider.open_session(owner)
    await provider.open_session(new_owner())  # The cancelled one holds no capacity.


async def test_cancelled_release_still_ends_ownership(provider: ScopedSessionProvider) -> None:
    scope = await provider.open_session(new_owner())
    gate = Gate()
    (await context_of(provider, scope)).close.side_effect = gate.call
    await cancel_at(gate, asyncio.create_task(provider.close_session(scope)))
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope)


async def test_unconfirmed_close_keeps_ownership(
    provider: ScopedSessionProvider, manager: BrowserManager
) -> None:
    scope = await provider.open_session(new_owner())
    (await context_of(provider, scope)).close.side_effect = Error("close failed")
    with pytest.raises(SessionCloseError):
        await provider.close_session(scope)
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(scope)
    await manager.shutdown()
    await provider.close_session(scope)
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope)


async def test_hung_close_is_bounded_and_recoverable(
    provider: ScopedSessionProvider, manager: BrowserManager
) -> None:
    scope = await provider.open_session(new_owner())
    (await context_of(provider, scope)).close.side_effect = Gate().call
    with pytest.raises(BrowserUnresponsiveError):
        await provider.close_session(scope)
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(scope)
    await manager.shutdown()
    await provider.close_session(scope)


async def test_disconnected_browser_is_unavailable_only_to_the_owner(
    provider: ScopedSessionProvider, browser: MagicMock
) -> None:
    scope = await provider.open_session(new_owner())
    browser.is_connected.return_value = False
    with pytest.raises(SessionUnavailableError) as caught:
        await provider.get_session(scope)
    assert caught.value.__cause__ is not None
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope.model_copy(update={"owner": new_owner()}))


# --- expiry ----------------------------------------------------------------------------


async def test_expiry_closes_the_context_but_not_the_ownership(manager: BrowserManager) -> None:
    provider = ScopedSessionProvider(manager, SessionIsolationConfig(session_lifetime_ms=50))
    owner = new_owner()
    scope = await provider.open_session(owner)
    session = await provider.get_session(scope)
    async with asyncio.timeout(2):
        while not session.closed:
            await asyncio.sleep(0.005)
    with pytest.raises(SessionUnavailableError, match="expired"):
        await provider.get_session(scope)
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope.model_copy(update={"owner": new_owner()}))
    with pytest.raises(SessionAlreadyAllocatedError):
        await provider.open_session(owner)
    await asyncio.gather(*(provider.open_session(new_owner()) for _ in range(2)))
    await provider.close_session(scope)


async def test_failed_expiry_is_logged_and_still_denies_access(
    manager: BrowserManager, caplog: pytest.LogCaptureFixture
) -> None:
    provider = ScopedSessionProvider(manager, SessionIsolationConfig(session_lifetime_ms=50))
    scope = await provider.open_session(new_owner())
    (await context_of(provider, scope)).close.side_effect = Error("close failed")
    async with asyncio.timeout(2):
        while "could not be closed" not in caplog.text:
            await asyncio.sleep(0.005)
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(scope)


async def test_release_during_expiry_closes_once(manager: BrowserManager) -> None:
    provider = ScopedSessionProvider(manager, SessionIsolationConfig(session_lifetime_ms=20))
    scope = await provider.open_session(new_owner())
    context, gate = await context_of(provider, scope), Gate()
    context.close.side_effect = gate.call
    await asyncio.wait_for(gate.entered.wait(), timeout=2)
    release = asyncio.create_task(provider.close_session(scope))
    await asyncio.sleep(0)
    gate.opened.set()
    await release
    context.close.assert_awaited_once()
    with pytest.raises(UnauthorizedSessionError):
        await provider.get_session(scope)


# --- storage state ---------------------------------------------------------------------


async def test_state_is_only_importable_by_its_tenant(
    provider: ScopedSessionProvider, browser: MagicMock
) -> None:
    owner = new_owner()
    state = await provider.export_storage_state(await provider.open_session(owner))
    browser.new_context.reset_mock()
    with pytest.raises(UnauthorizedStorageStateError):
        await provider.open_session(new_owner(), storage_state=state)
    browser.new_context.assert_not_awaited()
    sibling = owner.model_copy(update={"execution_id": uuid4()})
    await provider.open_session(sibling, storage_state=state)
    assert browser.new_context.await_args.kwargs["storage_state"] == STATE


def test_state_does_not_leak() -> None:
    state = BrowserStorageState(uuid4(), cast(Any, STATE))
    assert SECRET not in repr(state) + str(state)
    for leak in (pickle.dumps, copy.copy, copy.deepcopy):
        with pytest.raises(TypeError, match="credentials") as caught:
            leak(state)
        assert SECRET not in str(caught.value)


@pytest.mark.parametrize("failure", [Error("export failed"), Gate().call])
async def test_failed_or_hung_export_is_typed(manager: BrowserManager, failure: object) -> None:
    provider = ScopedSessionProvider(manager, SessionIsolationConfig(export_timeout_ms=20))
    scope = await provider.open_session(new_owner())
    (await context_of(provider, scope)).storage_state.side_effect = failure
    with pytest.raises(StorageStateError):
        await provider.export_storage_state(scope)


async def test_export_is_discarded_if_released_meanwhile(provider: ScopedSessionProvider) -> None:
    scope = await provider.open_session(new_owner())
    gate = Gate(STATE)
    (await context_of(provider, scope)).storage_state.side_effect = gate.call
    export = asyncio.create_task(provider.export_storage_state(scope))
    await asyncio.wait_for(gate.entered.wait(), timeout=2)
    await provider.close_session(scope)
    gate.opened.set()
    with pytest.raises(UnauthorizedSessionError):
        await export
