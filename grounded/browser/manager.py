"""Process-local Chromium lifecycle and session ownership."""

import asyncio
import logging
from contextlib import suppress
from types import TracebackType
from typing import Self
from uuid import UUID

from playwright.async_api import (
    Browser,
    BrowserContext,
    Error,
    Page,
    Playwright,
    StorageState,
    async_playwright,
)

from grounded.browser._lifecycle import settle
from grounded.browser.config import BrowserConfig, BrowserSessionConfig
from grounded.browser.errors import (
    BrowserCleanupError,
    BrowserUnavailableError,
    BrowserUnresponsiveError,
    SessionAllocationError,
    SessionCapacityError,
    SessionCloseError,
    SessionNotFoundError,
    SessionUnusableError,
)
from grounded.browser.session import BrowserSession

_LOGGER = logging.getLogger(__name__)


def _limit_pages(context: BrowserContext, limit: int) -> None:
    """Close pages opened beyond ``limit``, so a site cannot open tabs without bound."""
    closing: set[asyncio.Task[None]] = set()  # The event loop keeps only weak references.

    async def close(page: Page) -> None:
        with suppress(Error):  # The page or its context is already gone.
            await page.close()

    def on_page(page: Page) -> None:
        if len(context.pages) > limit:
            task = asyncio.create_task(close(page))
            closing.add(task)
            task.add_done_callback(closing.discard)

    context.on("page", on_page)


class BrowserManager:
    """Own one Playwright runtime and one local Chromium process on one event loop."""

    def __init__(self, config: BrowserConfig | None = None) -> None:
        self._config = config if config is not None else BrowserConfig()
        self._lock = asyncio.Lock()
        self._runtime: Playwright | None = None
        self._browser: Browser | None = None
        self._sessions: dict[UUID, BrowserSession] = {}
        # Contexts that failed to close. They hold capacity until confirmed closed.
        self._orphans: set[BrowserContext] = set()
        self._late_drivers: set[asyncio.Task[None]] = set()
        self._unresponsive = False
        self._stopping = False

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.shutdown()

    async def start(self) -> None:
        """Start Chromium once. Shut down before restarting a disconnected browser."""
        async with self._lock:
            if self._runtime is not None:
                self._require_browser()
                return
            await settle(self._start(), rollback=self._cancel_start)

    async def _start(self) -> None:
        try:
            self._runtime = await self._start_driver()
            self._browser = await self._runtime.chromium.launch(
                channel="chromium",
                headless=self._config.headless,
                timeout=self._config.launch_timeout_ms,
                chromium_sandbox=True,
            )
            self._require_browser()
        except Exception as exc:
            try:
                if self._runtime is not None:
                    await self._shutdown()
            except Exception as cleanup:
                failures = ExceptionGroup("Browser startup and cleanup failed", [exc, cleanup])
                message = "Could not start Chromium or finish cleanup"
                raise BrowserUnavailableError(message) from failures
            if isinstance(exc, Error):
                raise BrowserUnavailableError("Could not start Chromium") from exc
            raise

    async def _start_driver(self) -> Playwright:
        starting = asyncio.create_task(async_playwright().start())
        done, _ = await asyncio.wait({starting}, timeout=self._config.launch_timeout_ms / 1000)
        if not done:
            # Playwright exposes no handle to a starting driver, and cancelling would orphan
            # its process. Stop it if it ever finishes starting.
            late = asyncio.create_task(self._stop_late_driver(starting))
            self._late_drivers.add(late)
            late.add_done_callback(self._late_drivers.discard)
            raise BrowserUnavailableError("Timed out starting the Playwright driver")
        return starting.result()

    async def _stop_late_driver(self, starting: asyncio.Task[Playwright]) -> None:
        try:
            await (await starting).stop()
        except Exception:
            _LOGGER.warning("A Playwright driver that started late failed", exc_info=True)

    async def _cancel_start(self, result: None) -> None:
        await self._shutdown()

    def _require_browser(self) -> Browser:
        if self._stopping:
            raise BrowserUnavailableError("Browser requires shutdown after incomplete cleanup")
        if self._unresponsive:
            raise BrowserUnresponsiveError("Browser is unresponsive; shut down the manager")
        if self._browser is None or not self._browser.is_connected():
            raise BrowserUnavailableError("Chromium is unavailable")
        return self._browser

    async def create_session(
        self,
        config: BrowserSessionConfig | None = None,
        *,
        storage_state: StorageState | None = None,
    ) -> BrowserSession:
        """Allocate a context and initial page, rolling back cancelled allocations.

        This performs no authorization. ``ScopedSessionProvider`` checks who may use
        a session or a storage state.
        """
        settings = config if config is not None else BrowserSessionConfig()
        async with self._lock:
            browser = self._require_browser()
            self._sessions = {
                session_id: session
                for session_id, session in self._sessions.items()
                if not session.closed
            }
            if len(self._sessions) + len(self._orphans) >= self._config.max_sessions:
                if self._orphans:
                    raise BrowserUnavailableError(
                        "Contexts that failed to close hold session capacity; shut down the manager"
                    )
                raise SessionCapacityError("Browser session capacity reached")
            return await settle(
                self._allocate(browser, settings, storage_state), rollback=self._discard
            )

    async def _allocate(
        self,
        browser: Browser,
        settings: BrowserSessionConfig,
        storage_state: StorageState | None,
    ) -> BrowserSession:
        context: BrowserContext | None = None
        try:
            async with asyncio.timeout(self._config.lifecycle_timeout_ms / 1000):
                context = await browser.new_context(
                    viewport={"width": settings.viewport_width, "height": settings.viewport_height},
                    locale=settings.locale,
                    timezone_id=settings.timezone_id,
                    # An empty list denies every permission; omitting it leaves prompts.
                    permissions=[],
                    storage_state=storage_state,
                )
                context.set_default_timeout(settings.operation_timeout_ms)
                _limit_pages(context, settings.max_pages)
                page = await context.new_page()
            if not browser.is_connected():
                raise BrowserUnavailableError("Chromium disconnected during allocation")
        except TimeoutError as exc:
            # Closing the context would hang too; shutdown() tears the browser down.
            self._unresponsive = True
            raise BrowserUnresponsiveError("Timed out allocating a browser session") from exc
        except Exception as exc:
            if context is not None:
                try:
                    await self._close_unowned(context)
                except Exception as cleanup:
                    self._hold(context)
                    raise BrowserCleanupError(
                        "Session allocation and cleanup failed", [exc, cleanup]
                    ) from None
            if isinstance(exc, Error):
                if not browser.is_connected():
                    message = "Chromium disconnected during allocation"
                    raise BrowserUnavailableError(message) from exc
                raise SessionAllocationError("Could not allocate a browser session") from exc
            raise

        session = BrowserSession(
            context=context, page=page, close_timeout_ms=self._config.lifecycle_timeout_ms
        )
        self._sessions[session.session_id] = session
        return session

    async def _close_unowned(self, context: BrowserContext) -> None:
        try:
            async with asyncio.timeout(self._config.lifecycle_timeout_ms / 1000):
                await context.close()
        except TimeoutError:
            self._unresponsive = True
            raise

    def _hold(self, context: BrowserContext) -> None:
        _LOGGER.warning("A browser context failed to close and still holds a session slot")
        self._orphans.add(context)
        context.on("close", lambda _: self._orphans.discard(context))

    async def _discard(self, session: BrowserSession) -> None:
        """Roll back a session whose caller never received it."""
        try:
            await self._close(session)
        except Exception:
            del self._sessions[session.session_id]
            self._hold(session.context)
            raise

    async def get_session(self, session_id: UUID) -> BrowserSession:
        # No lock: nothing here awaits, and lookups must not queue behind a slow operation.
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionNotFoundError(f"Session {session_id} is not active")
        if self._browser is not None and not self._browser.is_connected():
            raise BrowserUnavailableError("Chromium is unavailable")
        if session.closed:
            raise SessionNotFoundError(f"Session {session_id} is not active")
        self._require_browser()
        if not session.usable:
            raise SessionUnusableError(f"Session {session_id} is unusable; close it")
        return session

    async def close_session(self, session_id: UUID) -> None:
        """Release a known session. Repeated or unknown IDs raise SessionNotFoundError."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.closed:
                raise SessionNotFoundError(f"Session {session_id} is not active")
            if self._unresponsive:
                raise BrowserUnresponsiveError("Browser is unresponsive; shut down the manager")
            await settle(self._close(session))

    async def _close(self, session: BrowserSession) -> None:
        try:
            await session.close()
        except BrowserUnresponsiveError:
            self._unresponsive = True
            raise
        self._sessions.pop(session.session_id, None)

    async def shutdown(self) -> None:
        """Attempt every cleanup step and surface failures together."""
        async with self._lock:
            await settle(self._shutdown())

    async def _shutdown(self) -> None:
        self._stopping = True
        errors: list[Exception] = []
        limit = self._config.shutdown_timeout_ms / 1000
        for session in list(self._sessions.values()):
            # Closing the browser releases contexts that cannot be closed one by one.
            if self._unresponsive:
                break
            retried = session._close_attempted
            try:
                await self._close(session)
            except Exception as exc:
                # The first failure was already raised, and a repeated close can never be
                # confirmed. Closing the browser below releases the context.
                if not (retried and isinstance(exc, SessionCloseError)):
                    errors.append(exc)
        if self._browser is not None:
            try:
                async with asyncio.timeout(limit):
                    await self._browser.close()
            except Exception as exc:
                errors.append(exc)
            else:
                self._browser = None
        if self._runtime is not None:
            try:
                async with asyncio.timeout(limit):
                    await self._runtime.stop()
            except Exception as exc:
                errors.append(exc)
            else:
                self._runtime = None
                self._browser = None
        if self._browser is None:
            for session in self._sessions.values():
                session._mark_closed()
            self._sessions.clear()
            self._orphans.clear()
            self._unresponsive = False
        self._stopping = self._runtime is not None
        if errors:
            raise BrowserCleanupError("Browser shutdown failed", errors)
