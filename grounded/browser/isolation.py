"""Session ownership and storage-state handling on top of ``BrowserManager``.

Browser contexts isolate browsing state logically. They share one browser process and
are not a security boundary against hostile tenants.
"""

import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field
from typing import NoReturn
from uuid import UUID

from playwright.async_api import Error, StorageState

from grounded.browser.config import BrowserSessionConfig, SessionIsolationConfig
from grounded.browser.errors import (
    BrowserManagerError,
    SessionAlreadyAllocatedError,
    SessionNotFoundError,
    StorageStateError,
    UnauthorizedStorageStateError,
)
from grounded.browser.manager import BrowserManager
from grounded.browser.session import BrowserSession
from grounded.errors import SessionUnavailableError, UnauthorizedSessionError
from grounded.models.session import ExecutionScope, SessionOwner

_LOGGER = logging.getLogger(__name__)


class BrowserStorageState:
    """Cookies and local storage exported from one tenant's session.

    Holds live credentials. It is kept in memory only, hides its content from ``repr``
    and refuses to be pickled or copied. Only ``ScopedSessionProvider`` creates it.
    """

    __slots__ = ("_state", "_tenant_id")

    def __init__(self, tenant_id: UUID, state: StorageState) -> None:
        self._tenant_id = tenant_id
        self._state = state

    @property
    def tenant_id(self) -> UUID:
        return self._tenant_id

    def __repr__(self) -> str:
        return f"BrowserStorageState(tenant_id={self._tenant_id}, state=<redacted>)"

    def __reduce_ex__(self, protocol: object) -> NoReturn:
        raise TypeError("browser storage state holds credentials and cannot be serialized")


@dataclass(eq=False, slots=True)
class _Lease:
    """Ownership of one session. It outlives the context until explicitly released."""

    owner: SessionOwner
    session: BrowserSession
    deadline: float
    timer: asyncio.TimerHandle | None = None
    expiry: asyncio.Task[None] | None = field(default=None, repr=False)


class ScopedSessionProvider:
    """Allocate, authorize and release sessions for trusted execution scopes.

    Implements ``SessionProvider``. The caller owns the manager's lifecycle and must not
    hand the manager to code that should be limited to one scope. Like the manager, this
    belongs to one event loop and its records are not durable.
    """

    def __init__(
        self, manager: BrowserManager, config: SessionIsolationConfig | None = None
    ) -> None:
        self._manager = manager
        self._config = config if config is not None else SessionIsolationConfig()
        self._leases: dict[UUID, _Lease] = {}
        self._allocating: set[SessionOwner] = set()

    async def open_session(
        self,
        owner: SessionOwner,
        config: BrowserSessionConfig | None = None,
        *,
        storage_state: BrowserStorageState | None = None,
    ) -> ExecutionScope:
        """Allocate the owner's only session in a new context.

        The context starts empty unless ``storage_state``, exported by the same tenant,
        is given. Allocation failures raise ``BrowserManagerError`` subclasses.
        """
        if storage_state is not None and storage_state.tenant_id != owner.tenant_id:
            raise UnauthorizedStorageStateError("Storage state belongs to another tenant")
        if owner in self._allocating or any(x.owner == owner for x in self._leases.values()):
            raise SessionAlreadyAllocatedError("Owner already has a session; release it first")
        self._allocating.add(owner)
        try:
            session = await self._manager.create_session(
                config, storage_state=None if storage_state is None else storage_state._state
            )
            # Nothing awaits between allocation and registration, so cancellation cannot
            # leave a session without an owner. The manager rolls back earlier ones.
            self._register(owner, session)
        finally:
            self._allocating.discard(owner)
        return ExecutionScope(owner=owner, session_id=session.session_id)

    def _register(self, owner: SessionOwner, session: BrowserSession) -> None:
        loop = asyncio.get_running_loop()
        lease = _Lease(owner, session, loop.time() + self._config.session_lifetime_ms / 1000)
        lease.timer = loop.call_at(lease.deadline, self._start_expiry, lease)
        self._leases[session.session_id] = lease

    def _authorize(self, scope: ExecutionScope) -> _Lease:
        lease = self._leases.get(scope.session_id)
        if lease is None or lease.owner != scope.owner:
            raise UnauthorizedSessionError("Scope does not own a session with this ID")
        return lease

    async def get_session(self, scope: ExecutionScope) -> BrowserSession:
        """Return the scope's usable session. See ``SessionProvider`` for the contract."""
        lease = self._authorize(scope)
        if asyncio.get_running_loop().time() >= lease.deadline:
            raise SessionUnavailableError("Session has expired")
        try:
            return await self._manager.get_session(scope.session_id)
        except BrowserManagerError as exc:
            raise SessionUnavailableError("Session is not usable") from exc

    async def close_session(self, scope: ExecutionScope) -> None:
        """Close the scope's session and end its ownership.

        If closure cannot be confirmed, this raises a ``BrowserManagerError`` and the scope
        keeps the unusable session. Releasing a context that is already gone succeeds.
        """
        await self._close(self._authorize(scope))

    async def _close(self, lease: _Lease) -> None:
        try:
            await self._close_context(lease)
        finally:
            # Also reached when the caller is cancelled after the context has closed.
            if lease.session.closed:
                if lease.timer is not None:
                    lease.timer.cancel()
                self._leases.pop(lease.session.session_id, None)

    async def _close_context(self, lease: _Lease) -> None:
        with suppress(SessionNotFoundError):  # Already closed.
            await self._manager.close_session(lease.session.session_id)

    def _start_expiry(self, lease: _Lease) -> None:
        # The lease holds the task because the event loop keeps only a weak reference.
        lease.expiry = asyncio.create_task(self._expire(lease))

    async def _expire(self, lease: _Lease) -> None:
        """Close an expired context to free its capacity. The lease stays owned."""
        try:
            await self._close_context(lease)
        except BrowserManagerError:
            _LOGGER.warning(
                "Expired session %s could not be closed", lease.session.session_id, exc_info=True
            )

    async def export_storage_state(self, scope: ExecutionScope) -> BrowserStorageState:
        """Export cookies and local storage for reuse by the same tenant.

        IndexedDB and session storage are not included. Nothing is written to disk.
        """
        session = await self.get_session(scope)
        try:
            async with asyncio.timeout(self._config.export_timeout_ms / 1000):
                state = await session.context.storage_state()
        except (Error, TimeoutError) as exc:
            raise StorageStateError("Could not export browser storage state") from exc
        # The session may have been released or expired while the export was running.
        await self.get_session(scope)
        return BrowserStorageState(scope.owner.tenant_id, state)
