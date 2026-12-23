from pathlib import Path

import pytest

from grounded.browser import BrowserManager, BrowserSessionConfig, BrowserUnavailableError

pytestmark = pytest.mark.integration


async def test_local_navigation_context_isolation_and_cleanup(tmp_path: Path) -> None:
    fixture = tmp_path / "fixture.html"
    fixture.write_text(
        "<title>Grounded fixture</title><h1>Chromium is ready</h1>", encoding="utf-8"
    )
    async with BrowserManager() as manager:
        first = await manager.create_session(
            BrowserSessionConfig(
                viewport_width=640, viewport_height=480, timezone_id="Europe/Paris"
            )
        )
        second = await manager.create_session()
        assert first.session_id != second.session_id
        await first.page.goto(fixture.as_uri())
        assert await first.page.title() == "Grounded fixture"
        assert await first.page.get_by_role("heading").inner_text() == "Chromium is ready"
        assert first.page.viewport_size == {"width": 640, "height": 480}
        assert await first.page.evaluate("Intl.DateTimeFormat().resolvedOptions().timeZone") == (
            "Europe/Paris"
        )
        await first.context.add_cookies(
            [{"name": "fixture", "value": "test", "url": "https://example.test"}]
        )
        assert await first.context.cookies() != []
        assert await second.context.cookies() == []
        screenshot = await first.page.screenshot()
        assert screenshot.startswith(b"\x89PNG\r\n\x1a\n")
        await manager.close_session(first.session_id)
        assert first.page.is_closed()
        assert not second.page.is_closed()
    assert second.page.is_closed()
    with pytest.raises(BrowserUnavailableError):
        await manager.create_session()
