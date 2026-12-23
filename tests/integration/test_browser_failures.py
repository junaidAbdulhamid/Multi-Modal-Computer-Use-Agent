"""Failure modes that mocks cannot show, against real headless Chromium."""

import asyncio
import os
import signal
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from zoneinfo import available_timezones

import pytest

from grounded.browser import (
    BrowserConfig,
    BrowserManager,
    BrowserSessionConfig,
    BrowserUnavailableError,
    BrowserUnresponsiveError,
    SessionNotFoundError,
    SessionUnusableError,
)

pytestmark = pytest.mark.integration


def _chromium_pids() -> list[int]:
    """Chromium processes descended from this test process only."""
    output = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, check=True
    ).stdout
    rows = [line.split(None, 2) for line in output.splitlines()]
    mine = {os.getpid()}
    while found := {int(r[0]) for r in rows if int(r[1]) in mine} - mine:
        mine |= found
    mine.remove(os.getpid())  # Its own arguments may mention Chromium.
    return [int(r[0]) for r in rows if int(r[0]) in mine and "chrom" in r[2].lower()]


def _signal(pids: list[int], value: signal.Signals) -> None:
    for pid in pids:
        with suppress(ProcessLookupError):
            os.kill(pid, value)


@contextmanager
def _paused_chromium() -> Iterator[None]:
    pids = _chromium_pids()
    assert pids
    _signal(pids, signal.SIGSTOP)
    try:
        yield
    finally:
        _signal(pids, signal.SIGCONT)


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX signals")
async def test_frozen_browser_is_bounded_and_recoverable() -> None:
    config = BrowserConfig(lifecycle_timeout_ms=1_000)
    manager = BrowserManager(config)
    await manager.start()
    session = await manager.create_session()
    with _paused_chromium():
        with pytest.raises(BrowserUnresponsiveError):
            await asyncio.wait_for(manager.create_session(), timeout=10)
        with pytest.raises(BrowserUnresponsiveError):
            await asyncio.wait_for(manager.get_session(session.session_id), timeout=1)
        # Playwright force-kills an unresponsive browser after 30 seconds.
        await asyncio.wait_for(manager.shutdown(), timeout=60)
    assert session.closed
    async with manager:
        await manager.create_session()


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX signals")
async def test_killed_browser_can_be_shut_down_and_restarted() -> None:
    manager = BrowserManager()
    await manager.start()
    session = await manager.create_session()
    _signal(_chromium_pids(), signal.SIGKILL)
    async with asyncio.timeout(10):
        while not session.closed:
            await asyncio.sleep(0.05)
    with pytest.raises(BrowserUnavailableError):
        await manager.get_session(session.session_id)
    await manager.shutdown()
    async with manager:
        await manager.create_session()


async def test_out_of_band_closes_are_noticed() -> None:
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        session = await manager.create_session()
        await session.context.close()
        assert session.closed
        with pytest.raises(SessionNotFoundError):
            await manager.get_session(session.session_id)
        replacement = await manager.create_session()
        await replacement.page.close()
        with pytest.raises(SessionUnusableError):
            await manager.get_session(replacement.session_id)
        await manager.close_session(replacement.session_id)
        await manager.create_session()


async def test_cancelled_allocation_releases_its_slot() -> None:
    async with BrowserManager(BrowserConfig(max_sessions=1)) as manager:
        task = asyncio.create_task(manager.create_session())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await manager.create_session()


async def test_every_accepted_time_zone_works_in_chromium() -> None:
    accepted = []
    for name in sorted(available_timezones()):
        try:
            accepted.append(BrowserSessionConfig(timezone_id=name))
        except ValueError:
            continue
    rejected = []
    async with BrowserManager() as manager:
        for config in accepted:
            try:
                session = await manager.create_session(config)
            except Exception:
                rejected.append(config.timezone_id)
            else:
                await manager.close_session(session.session_id)
    assert rejected == []
