"""Local Chromium session management."""

from grounded.browser.config import BrowserConfig, BrowserSessionConfig, SessionIsolationConfig
from grounded.browser.errors import (
    BrowserCleanupError,
    BrowserManagerError,
    BrowserUnavailableError,
    BrowserUnresponsiveError,
    SessionAllocationError,
    SessionAlreadyAllocatedError,
    SessionCapacityError,
    SessionCloseError,
    SessionNotFoundError,
    SessionUnusableError,
    StorageStateError,
    UnauthorizedStorageStateError,
)
from grounded.browser.isolation import BrowserStorageState, ScopedSessionProvider
from grounded.browser.manager import BrowserManager
from grounded.browser.provider import SessionProvider
from grounded.browser.session import BrowserSession
from grounded.browser.targets import ResolvedTarget, TargetResolver

__all__ = [
    "BrowserCleanupError",
    "BrowserConfig",
    "BrowserManager",
    "BrowserManagerError",
    "BrowserSession",
    "BrowserSessionConfig",
    "BrowserStorageState",
    "BrowserUnavailableError",
    "BrowserUnresponsiveError",
    "ResolvedTarget",
    "ScopedSessionProvider",
    "SessionAllocationError",
    "SessionAlreadyAllocatedError",
    "SessionCapacityError",
    "SessionCloseError",
    "SessionIsolationConfig",
    "SessionNotFoundError",
    "SessionProvider",
    "SessionUnusableError",
    "StorageStateError",
    "TargetResolver",
    "UnauthorizedStorageStateError",
]
