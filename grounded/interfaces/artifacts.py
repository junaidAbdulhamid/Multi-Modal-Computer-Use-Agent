"""Artifact storage protocol, used to turn downloaded files into evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from grounded.models.observation import ArtifactRef
from grounded.models.session import ExecutionScope


@runtime_checkable
class ArtifactSink(Protocol):
    async def store(
        self, scope: ExecutionScope, source: Path, *, content_type: str | None = None
    ) -> ArtifactRef:
        """Copy ``source`` into storage and return a reference with ``sha256`` set.

        The caller keeps ownership of ``source`` and deletes it afterwards. The
        returned URI is never derived from the source file name.
        """
        ...
