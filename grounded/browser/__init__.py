"""Local Chromium session management."""

from grounded.browser.config import BrowserConfig, BrowserSessionConfig
from grounded.browser.errors import (
    BrowserCleanupError,
    BrowserManagerError,
    BrowserUnavailableError,
    BrowserUnresponsiveError,
    SessionAllocationError,
    SessionCapacityError,
    SessionCloseError,
    SessionNotFoundError,
    SessionUnusableError,
)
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
    "BrowserUnavailableError",
    "BrowserUnresponsiveError",
    "ResolvedTarget",
    "SessionAllocationError",
    "SessionCapacityError",
    "SessionCloseError",
    "SessionNotFoundError",
    "SessionProvider",
    "SessionUnusableError",
    "TargetResolver",
]
