"""Errors exposed by the browser manager."""

from collections.abc import Sequence


class BrowserManagerError(RuntimeError):
    """Base for browser lifecycle and allocation errors."""


class BrowserUnavailableError(BrowserManagerError):
    """The managed browser could not start or is unavailable."""


class BrowserUnresponsiveError(BrowserUnavailableError):
    """A browser lifecycle call exceeded its time limit. Shut the manager down."""


class SessionNotFoundError(BrowserManagerError):
    """The given UUID does not identify an active managed session."""


class SessionUnusableError(BrowserManagerError):
    """The session is open but its initial page is gone or it is being closed.

    It keeps its capacity slot until closed.
    """


class SessionCapacityError(BrowserManagerError):
    """All configured session slots are occupied."""


class SessionAllocationError(BrowserManagerError):
    """Chromium rejected or failed a session allocation."""


class SessionCloseError(BrowserManagerError):
    """A session context could not be confirmed closed."""


class SessionAlreadyAllocatedError(BrowserManagerError):
    """The owner already holds a session, possibly an unusable one, or is allocating it."""


class StorageStateError(BrowserManagerError):
    """Browser storage state could not be exported."""


class UnauthorizedStorageStateError(StorageStateError):
    """The storage state was exported by a different tenant."""


class BrowserCleanupError(BrowserManagerError, ExceptionGroup[Exception]):
    """One or more cleanup steps failed; the failures are in ``exceptions``."""

    def derive(self, excs: Sequence[Exception]) -> "BrowserCleanupError":  # type: ignore[override]
        return BrowserCleanupError(self.message, excs)
