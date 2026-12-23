"""Authorized session retrieval."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from grounded.browser.session import BrowserSession
from grounded.models.session import ExecutionScope


@runtime_checkable
class SessionProvider(Protocol):
    """The only way an executor obtains a browser session. Default deny."""

    async def get_session(self, scope: ExecutionScope) -> BrowserSession:
        """Return the usable session that ``scope`` owns.

        Raises ``UnauthorizedSessionError`` unless a live ownership record matches
        every identifier in ``scope``. Unknown, released and foreign sessions are
        indistinguishable. Raises ``SessionUnavailableError`` if the scope owns the
        session but it is closed or unusable, or the browser is down. Ownership is
        checked before availability. Call once per action; do not cache the result.
        """
        ...
