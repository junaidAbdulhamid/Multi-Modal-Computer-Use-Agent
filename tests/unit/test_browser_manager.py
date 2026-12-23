import asyncio
from dataclasses import dataclass
from datetime import UTC
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from playwright.async_api import Browser, BrowserContext, BrowserType, Error, Page, Playwright

from grounded.browser import (
    BrowserCleanupError,
    BrowserConfig,
    BrowserManager,
    BrowserSession,
    BrowserSessionConfig,
    BrowserUnavailableError,
    BrowserUnresponsiveError,
    SessionAllocationError,
    SessionCapacityError,
    SessionCloseError,
    SessionNotFoundError,
    SessionUnusableError,
)


@dataclass
class Driver:
    controller: MagicMock
    runtime: MagicMock
    browser: MagicMock
    context: MagicMock


def make_context() -> MagicMock:
    context = MagicMock(spec=BrowserContext)
    page = MagicMock(spec=Page)
    page.is_closed.return_value = False
    context.new_page.return_value = page
    return context


def fire_close(context: MagicMock) -> None:
    for call in context.on.call_args_list:
        if call.args[0] == "close":
            call.args[1](context)


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> Driver:
    context = make_context()
    browser = MagicMock(spec=Browser)
    browser.is_connected.return_value = True
    browser.new_context.return_value = context
    runtime = MagicMock(spec=Playwright)
    runtime.chromium = MagicMock(spec=BrowserType)
    runtime.chromium.launch.return_value = browser
    controller = MagicMock()
    controller.start = AsyncMock(return_value=runtime)
    monkeypatch.setattr("grounded.browser.manager.async_playwright", lambda: controller)
    return Driver(controller, runtime, browser, context)


async def test_lifecycle_and_session_settings(driver: Driver) -> None:
    manager = BrowserManager(BrowserConfig(headless=False, launch_timeout_ms=1500))
    async with manager:
        await manager.start()
        driver.runtime.chromium.launch.assert_awaited_once_with(
            channel="chromium", headless=False, timeout=1500, chromium_sandbox=True
        )
        session = await manager.create_session(
            BrowserSessionConfig(
                viewport_width=800,
                viewport_height=600,
                locale="fr-FR",
                timezone_id="Europe/Paris",
                operation_timeout_ms=500,
            )
        )
        assert session.created_at.tzinfo is UTC
        assert session.page is driver.context.new_page.return_value
        assert await manager.get_session(session.session_id) is session
        driver.browser.new_context.assert_awaited_once_with(
            viewport={"width": 800, "height": 600},
            locale="fr-FR",
            timezone_id="Europe/Paris",
            permissions=[],
            storage_state=None,
        )
        driver.context.set_default_timeout.assert_called_once_with(500)
        await manager.close_session(session.session_id)
        assert session.closed
    await manager.shutdown()
    with pytest.raises(SessionNotFoundError):
        await manager.close_session(session.session_id)
    with pytest.raises(SessionNotFoundError):
        await manager.get_session(uuid4())
    driver.context.close.assert_awaited_once()
    driver.browser.close.assert_awaited_once()
    driver.runtime.stop.assert_awaited_once()


async def test_concurrent_allocations_respect_capacity_and_ids_are_unique(driver: Driver) -> None:
    driver.browser.new_context.side_effect = [make_context() for _ in range(3)]
    async with BrowserManager(BrowserConfig(max_sessions=2)) as manager:
        results = await asyncio.gather(
            *(manager.create_session() for _ in range(3)), return_exceptions=True
        )
        sessions = [result for result in results if isinstance(result, BrowserSession)]
        assert len({session.session_id for session in sessions}) == 2
        assert sum(isinstance(result, SessionCapacityError) for result in results) == 1
        assert driver.browser.new_context.await_count == 2
        await asyncio.gather(sessions[0].close(), sessions[0].close())
        first_context = cast(MagicMock, sessions[0].context)
        first_context.close.assert_awaited_once()
        with pytest.raises(SessionNotFoundError):
            await manager.get_session(sessions[0].session_id)
        replacement = await manager.create_session()
        assert replacement.session_id not in {session.session_id for session in sessions}


async def test_launch_failure_stops_playwright(driver: Driver) -> None:
    driver.runtime.chromium.launch.side_effect = Error("launch failed")
    manager = BrowserManager()
    with pytest.raises(BrowserUnavailableError, match="Could not start"):
        await manager.start()
    driver.runtime.stop.assert_awaited_once()
    driver.runtime.chromium.launch.side_effect = None
    async with manager:
        await manager.create_session()


async def test_driver_start_failure_is_typed(driver: Driver) -> None:
    driver.controller.start.side_effect = Error("driver failed")
    with pytest.raises(BrowserUnavailableError, match="Could not start"):
        await BrowserManager().start()
    driver.runtime.chromium.launch.assert_not_awaited()


async def test_hung_driver_start_is_bounded_and_stopped_if_it_finishes_late(
    driver: Driver,
) -> None:
    release = asyncio.Event()

    async def slow_start() -> object:
        await release.wait()
        return driver.runtime

    driver.controller.start.side_effect = slow_start
    manager = BrowserManager(BrowserConfig(launch_timeout_ms=20))
    with pytest.raises(BrowserUnavailableError, match="Timed out starting"):
        await asyncio.wait_for(manager.start(), timeout=2)
    driver.runtime.chromium.launch.assert_not_awaited()
    driver.runtime.stop.assert_not_awaited()
    release.set()
    async with asyncio.timeout(2):
        while not driver.runtime.stop.await_count:
            await asyncio.sleep(0)
    driver.controller.start.side_effect = None
    async with manager:
        await manager.create_session()


async def test_page_failure_releases_context_and_capacity(driver: Driver) -> None:
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        driver.context.new_page.side_effect = Error("page failed")
        with pytest.raises(SessionAllocationError) as failure:
            await manager.create_session()
        assert str(failure.value.__cause__) == "page failed"
        driver.context.close.assert_awaited_once()
        driver.browser.new_context.return_value = make_context()
        await manager.create_session()


async def test_failed_close_holds_slot_because_retry_cannot_confirm(driver: Driver) -> None:
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        session = await manager.create_session()
        # Playwright ignores a repeated close(): it returns without closing anything.
        driver.context.close.side_effect = [Error("close failed"), None]
        with pytest.raises(SessionCloseError):
            await manager.close_session(session.session_id)
        with pytest.raises(SessionUnusableError):
            await manager.get_session(session.session_id)
        with pytest.raises(SessionCloseError, match="unconfirmed"):
            await manager.close_session(session.session_id)
        assert not session.closed
        with pytest.raises(SessionCapacityError):
            await manager.create_session()
        fire_close(driver.context)
        assert session.closed
        driver.browser.new_context.return_value = make_context()
        assert await manager.create_session() is not session


async def test_failed_allocation_cleanup_only_holds_its_own_slot(driver: Driver) -> None:
    broken = make_context()
    broken.new_page.side_effect = Error("page failed")
    broken.close.side_effect = Error("close failed")
    driver.browser.new_context.side_effect = [driver.context, broken]
    async with BrowserManager(BrowserConfig(max_sessions=2)) as manager:
        healthy = await manager.create_session()
        with pytest.raises(BrowserCleanupError) as failure:
            await manager.create_session()
        assert [str(exc) for exc in failure.value.exceptions] == ["page failed", "close failed"]
        assert await manager.get_session(healthy.session_id) is healthy
        with pytest.raises(BrowserUnavailableError, match="shut down"):
            await manager.create_session()


async def test_cancelled_allocation_with_failed_rollback_is_reported(driver: Driver) -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    page = driver.context.new_page.return_value

    async def new_page() -> object:
        entered.set()
        await release.wait()
        return page

    driver.context.new_page.side_effect = new_page
    driver.context.close.side_effect = Error("close failed")
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        task = asyncio.create_task(manager.create_session())
        await asyncio.wait_for(entered.wait(), timeout=2)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(BrowserUnavailableError, match="shut down"):
            await manager.create_session()


async def hang(*args: object, **kwargs: object) -> None:
    await asyncio.Event().wait()


@pytest.mark.parametrize("stage", ["new_context", "new_page", "close"])
async def test_hung_context_call_times_out_and_shutdown_recovers(
    driver: Driver, stage: str
) -> None:
    config = BrowserConfig(lifecycle_timeout_ms=20)
    manager = BrowserManager(config)
    await manager.start()
    session = await manager.create_session()
    driver.browser.new_context.return_value = other = make_context()
    with pytest.raises(BrowserUnresponsiveError):
        if stage == "close":
            driver.context.close.side_effect = hang
            await manager.close_session(session.session_id)
        else:
            target = driver.browser if stage == "new_context" else other
            getattr(target, stage).side_effect = hang
            await manager.create_session()
    with pytest.raises(BrowserUnresponsiveError):
        await manager.create_session()
    await manager.shutdown()
    assert session.closed
    driver.browser.close.assert_awaited_once()
    driver.runtime.stop.assert_awaited_once()


async def test_hung_browser_close_still_stops_runtime(driver: Driver) -> None:
    manager = BrowserManager(BrowserConfig(shutdown_timeout_ms=20))
    await manager.start()
    driver.browser.close.side_effect = hang
    with pytest.raises(BrowserCleanupError):
        await manager.shutdown()
    driver.runtime.stop.assert_awaited_once()


@pytest.mark.parametrize("event", ["page_closed", "crash"])
async def test_dead_initial_page_is_not_returned(driver: Driver, event: str) -> None:
    async with BrowserManager() as manager:
        session = await manager.create_session()
        page = driver.context.new_page.return_value
        if event == "crash":
            page.on.call_args.args[1](page)
        else:
            page.is_closed.return_value = True
        with pytest.raises(SessionUnusableError):
            await manager.get_session(session.session_id)
        await manager.close_session(session.session_id)
        assert session.closed


async def test_disconnection_requires_shutting_down_before_restart(driver: Driver) -> None:
    manager = BrowserManager()
    with pytest.raises(BrowserUnavailableError):
        await manager.create_session()
    async with manager:
        session = await manager.create_session()
        driver.browser.is_connected.return_value = False
        for operation in (manager.start, manager.create_session):
            with pytest.raises(BrowserUnavailableError):
                await operation()
        with pytest.raises(BrowserUnavailableError):
            await manager.get_session(session.session_id)
    driver.runtime.stop.assert_awaited_once()


async def test_disconnection_during_context_creation_is_typed(driver: Driver) -> None:
    async def disconnect(**options: object) -> None:
        driver.browser.is_connected.return_value = False
        raise Error("connection lost")

    driver.browser.new_context.side_effect = disconnect
    async with BrowserManager() as manager:
        with pytest.raises(BrowserUnavailableError, match="disconnected during allocation"):
            await manager.create_session()


async def test_shutdown_attempts_every_step_and_preserves_failures(driver: Driver) -> None:
    other_context = make_context()
    driver.browser.new_context.side_effect = [driver.context, other_context]
    driver.context.close.side_effect = Error("context failed")
    driver.browser.close.side_effect = Error("browser failed")
    driver.runtime.stop.side_effect = [Error("driver failed"), None]
    manager = BrowserManager()
    await manager.start()
    await manager.create_session()
    await manager.create_session()
    with pytest.raises(BrowserCleanupError) as failure:
        await manager.shutdown()
    assert [str(exc.__cause__ or exc) for exc in failure.value.exceptions] == [
        "context failed",
        "browser failed",
        "driver failed",
    ]
    other_context.close.assert_awaited_once()
    with pytest.raises(BrowserUnavailableError):
        await manager.start()
    driver.context.close.side_effect = None
    driver.browser.close.side_effect = None
    await manager.shutdown()
    assert driver.runtime.stop.await_count == 2


async def test_context_manager_cleans_up_after_body_exception(driver: Driver) -> None:
    with pytest.raises(ValueError, match="body failed"):
        async with BrowserManager() as manager:
            await manager.create_session()
            raise ValueError("body failed")
    driver.context.close.assert_awaited_once()
    driver.runtime.stop.assert_awaited_once()


async def test_cancel_while_waiting_for_allocation_lock_does_not_create_context(
    driver: Driver,
) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def paused_page() -> object:
        entered.set()
        await release.wait()
        return driver.context.new_page.return_value

    driver.context.new_page.side_effect = paused_page
    async with BrowserManager() as manager:
        allocating = asyncio.create_task(manager.create_session())
        await asyncio.wait_for(entered.wait(), timeout=2)
        waiting = asyncio.create_task(manager.create_session())
        try:
            await asyncio.sleep(0)
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiting
        finally:
            release.set()
            await allocating
        driver.browser.new_context.assert_awaited_once()


@pytest.mark.parametrize("operation", ["start", "create_session", "close_session", "shutdown"])
async def test_cancellation_settles_and_cleans_up(driver: Driver, operation: str) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def pause(result: object = None) -> object:
        entered.set()
        await release.wait()
        return result

    manager = BrowserManager(BrowserConfig(max_sessions=1))
    task: asyncio.Task[Any]
    if operation == "start":

        async def launch(**options: object) -> object:
            return await pause(driver.browser)

        driver.runtime.chromium.launch.side_effect = launch
        task = asyncio.create_task(manager.start())
    else:
        await manager.start()
        if operation == "create_session":
            original_page = driver.context.new_page.return_value

            async def new_page() -> object:
                return await pause(original_page)

            driver.context.new_page.side_effect = new_page
            task = asyncio.create_task(manager.create_session())
        else:
            session = await manager.create_session()
            driver.context.close.side_effect = pause
            if operation == "close_session":
                task = asyncio.create_task(manager.close_session(session.session_id))
            else:
                task = asyncio.create_task(manager.shutdown())

    await asyncio.wait_for(entered.wait(), timeout=2)
    task.cancel()
    await asyncio.sleep(0)
    assert not task.done()
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    if operation in {"start", "shutdown"}:
        driver.runtime.stop.assert_awaited_once()
        with pytest.raises(BrowserUnavailableError):
            await manager.create_session()
    if operation != "start":
        driver.context.close.assert_awaited_once()
    if operation in {"create_session", "close_session"}:
        driver.browser.new_context.return_value = make_context()
        await manager.create_session()
    await manager.shutdown()
