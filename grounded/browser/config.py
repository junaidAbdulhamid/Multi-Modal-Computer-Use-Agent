"""Validated options for Chromium and its individual sessions."""

from functools import cache
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import Field, StrictBool, StrictInt, field_validator

from grounded.models.base import GroundedModel

TimeoutMs = Annotated[StrictInt, Field(gt=0, le=2_147_483_647)]


@cache
def _timezones() -> frozenset[str]:
    # "localtime" and "posixrules" are host files that Chromium does not accept.
    return frozenset(available_timezones() - {"localtime", "posixrules"})


class BrowserConfig(GroundedModel):
    """Options that apply to a single managed Chromium process."""

    headless: StrictBool = True
    max_sessions: StrictInt = Field(default=4, gt=0)
    # Applies separately to starting the Playwright driver and launching Chromium.
    launch_timeout_ms: TimeoutMs = 30_000
    # Limit for creating or closing a context and its page.
    lifecycle_timeout_ms: TimeoutMs = 30_000
    # Limit for closing the browser and runtime. Playwright force-kills a hung
    # browser after 30 s, so keep this above that.
    shutdown_timeout_ms: TimeoutMs = 45_000


class SessionIsolationConfig(GroundedModel):
    """Options that apply to every session a ``ScopedSessionProvider`` allocates."""

    # Hard limit from allocation, not an idle timeout. Expiry closes the context.
    session_lifetime_ms: TimeoutMs = 3_600_000
    export_timeout_ms: TimeoutMs = 30_000


class BrowserSessionConfig(GroundedModel):
    """Options that apply to a single browser context."""

    viewport_width: StrictInt = Field(default=1280, gt=0, le=32_767)
    viewport_height: StrictInt = Field(default=720, gt=0, le=32_767)
    locale: str = Field(
        default="en-US", max_length=128, pattern=r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$"
    )
    timezone_id: str = Field(default="UTC", min_length=1, max_length=128)
    operation_timeout_ms: TimeoutMs = 30_000
    # Includes the initial page. Pages opened beyond this are closed immediately.
    max_pages: StrictInt = Field(default=10, gt=0, le=1_000)

    @field_validator("timezone_id")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value not in _timezones():
            raise ValueError("timezone_id must be an IANA time zone")
        return value
