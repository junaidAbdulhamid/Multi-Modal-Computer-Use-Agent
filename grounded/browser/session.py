"""Runtime ownership of one browser context and its pages."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from playwright.async_api import BrowserContext, Page

from grounded.browser._lifecycle import settle
from grounded.browser.errors import BrowserUnresponsiveError, SessionCloseError
from grounded.models.base import new_id, utc_now


@dataclass(eq=False, frozen=True, slots=True)
class BrowserSession:
    """A session owns its context and all pages created in it.

    Use close() or the manager to close the context. Callers may use the page
    and context for browser operations while the session is open. Closing the
    context directly closes the session.
    """

    context: BrowserContext
    page: Page
    close_timeout_ms: int = 30_000
    session_id: UUID = field(default_factory=new_id, init=False)
    created_at: datetime = field(default_factory=utc_now, init=False)
    _closed: bool = field(default=False, init=False, repr=False)
    _close_attempted: bool = field(default=False, init=False, repr=False)
    _crashed: bool = field(default=False, init=False, repr=False)
    _close_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        # Lambdas, because Playwright cannot wrap bound methods of a slotted class.
        self.context.on("close", lambda _: self._mark_closed())
        self.page.on("crash", lambda _: object.__setattr__(self, "_crashed", True))

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def usable(self) -> bool:
        """False once closing has begun or the initial page has closed or crashed."""
        return not (self._closed or self._close_attempted or self._crashed or self.page.is_closed())

    async def close(self) -> None:
        """Close the context once, waiting for in-flight closure on cancellation."""
        async with self._close_lock:
            if not self._closed:
                await settle(self._close_context())

    async def _close_context(self) -> None:
        retry = self._close_attempted
        object.__setattr__(self, "_close_attempted", True)
        try:
            async with asyncio.timeout(self.close_timeout_ms / 1000):
                await self.context.close()
        except TimeoutError as exc:
            raise BrowserUnresponsiveError("Timed out closing the browser context") from exc
        except Exception as exc:
            raise SessionCloseError("Could not close the browser context") from exc
        # Playwright ignores a repeated close(), so only the close event confirms a retry.
        if retry and not self._closed:
            raise SessionCloseError("Context closure is unconfirmed; shut down the manager")
        self._mark_closed()

    def _mark_closed(self) -> None:
        object.__setattr__(self, "_closed", True)
