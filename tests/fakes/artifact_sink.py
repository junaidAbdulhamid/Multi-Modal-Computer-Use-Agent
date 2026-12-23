from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from grounded.models import ArtifactRef, ExecutionScope


class FakeArtifactSink:
    """Keeps stored bytes in memory, keyed by artifact URI."""

    def __init__(self) -> None:
        self.stored: dict[str, tuple[ExecutionScope, bytes]] = {}

    async def store(
        self, scope: ExecutionScope, source: Path, *, content_type: str | None = None
    ) -> ArtifactRef:
        data = source.read_bytes()
        uri = f"artifact://fake/{uuid4()}"
        self.stored[uri] = (scope, data)
        return ArtifactRef(uri=uri, content_type=content_type, sha256=sha256(data).hexdigest())
