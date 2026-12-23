"""Behavior every SessionProvider must have.

Subclass in a ``test_*.py`` file and provide a ``harness`` fixture.
"""

from __future__ import annotations

from typing import Protocol
from uuid import uuid4

import pytest

from grounded.browser import BrowserSession, SessionProvider
from grounded.errors import SessionUnavailableError, UnauthorizedSessionError
from grounded.models import ExecutionScope, SessionOwner


def new_owner() -> SessionOwner:
    return SessionOwner(tenant_id=uuid4(), task_id=uuid4(), execution_id=uuid4())


class ProviderHarness(Protocol):
    provider: SessionProvider

    async def allocate(self, owner: SessionOwner) -> ExecutionScope: ...

    async def release(self, scope: ExecutionScope) -> None: ...

    async def break_session(self, session: BrowserSession) -> None:
        """Make an allocated session unusable without releasing its ownership."""
        ...


class SessionProviderContract:
    async def test_owner_gets_its_session(self, harness: ProviderHarness) -> None:
        scope = await harness.allocate(new_owner())
        session = await harness.provider.get_session(scope)
        assert session.session_id == scope.session_id

    @pytest.mark.parametrize("field", ["tenant_id", "task_id", "execution_id"])
    async def test_any_owner_mismatch_is_unauthorized(
        self, harness: ProviderHarness, field: str
    ) -> None:
        scope = await harness.allocate(new_owner())
        owner = scope.owner.model_copy(update={field: uuid4()})
        with pytest.raises(UnauthorizedSessionError):
            await harness.provider.get_session(scope.model_copy(update={"owner": owner}))

    async def test_another_owners_session_is_unauthorized(self, harness: ProviderHarness) -> None:
        mine = await harness.allocate(new_owner())
        theirs = await harness.allocate(new_owner())
        forged = mine.model_copy(update={"session_id": theirs.session_id})
        with pytest.raises(UnauthorizedSessionError):
            await harness.provider.get_session(forged)

    async def test_unknown_session_is_unauthorized(self, harness: ProviderHarness) -> None:
        scope = ExecutionScope(owner=new_owner(), session_id=uuid4())
        with pytest.raises(UnauthorizedSessionError):
            await harness.provider.get_session(scope)

    async def test_released_session_is_unauthorized(self, harness: ProviderHarness) -> None:
        scope = await harness.allocate(new_owner())
        await harness.release(scope)
        with pytest.raises(UnauthorizedSessionError):
            await harness.provider.get_session(scope)

    async def test_broken_session_is_unavailable_only_to_its_owner(
        self, harness: ProviderHarness
    ) -> None:
        scope = await harness.allocate(new_owner())
        await harness.break_session(await harness.provider.get_session(scope))
        with pytest.raises(SessionUnavailableError):
            await harness.provider.get_session(scope)
        with pytest.raises(UnauthorizedSessionError):
            await harness.provider.get_session(scope.model_copy(update={"owner": new_owner()}))
