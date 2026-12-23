from __future__ import annotations

from uuid import UUID

from grounded.browser import BrowserSession
from grounded.errors import SessionUnavailableError, UnauthorizedSessionError
from grounded.models import ExecutionScope, SessionOwner


class FakeSessionProvider:
    """In-memory ownership records over sessions the test created."""

    def __init__(self) -> None:
        self._records: dict[UUID, tuple[SessionOwner, BrowserSession]] = {}

    def register(self, owner: SessionOwner, session: BrowserSession) -> ExecutionScope:
        if session.session_id in self._records:
            raise ValueError("session is already owned")
        self._records[session.session_id] = (owner, session)
        return ExecutionScope(owner=owner, session_id=session.session_id)

    def release(self, session_id: UUID) -> None:
        del self._records[session_id]

    async def get_session(self, scope: ExecutionScope) -> BrowserSession:
        record = self._records.get(scope.session_id)
        if record is None or record[0] != scope.owner:
            raise UnauthorizedSessionError("scope does not own a session with this id")
        session = record[1]
        if not session.usable:
            raise SessionUnavailableError("session is not usable")
        return session
