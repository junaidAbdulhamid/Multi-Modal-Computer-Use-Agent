"""Environment protocol. Independent of any concrete browser implementation."""

from __future__ import annotations

from typing import Protocol, runtime_checkable
from uuid import UUID

from grounded.models.observation import Observation


@runtime_checkable
class Environment(Protocol):
    """An isolated session that can be observed and must be closed."""

    @property
    def session_id(self) -> UUID: ...

    async def observe(self) -> Observation: ...

    async def close(self) -> None: ...
