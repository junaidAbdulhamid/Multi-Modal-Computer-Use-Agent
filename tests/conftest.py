"""Fixtures shared by every module: a loopback HTML site and a real Chromium session."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from grounded.browser import BrowserManager, BrowserSession

HTML_DIR = Path(__file__).parent / "fixtures" / "html"


class _FixtureHandler(SimpleHTTPRequestHandler):
    """Serves the fixture directory. ``*.txt`` is sent as an attachment."""

    def end_headers(self) -> None:
        if self.path.endswith(".txt"):
            self.send_header("Content-Disposition", "attachment")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def fixture_site() -> Iterator[str]:
    """Base URL of the fixtures. NAVIGATE rejects file://, so they are served over HTTP."""
    handler = partial(_FixtureHandler, directory=str(HTML_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
async def browser_session() -> AsyncIterator[BrowserSession]:
    async with BrowserManager() as manager:
        yield await manager.create_session()
