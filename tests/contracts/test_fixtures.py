"""The shared HTML fixtures must really respond, or executor tests prove nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from grounded.browser import BrowserSession

pytestmark = pytest.mark.integration


async def test_actions_page_responds(
    browser_session: BrowserSession, fixture_site: str, tmp_path: Path
) -> None:
    page = browser_session.page
    await page.goto(f"{fixture_site}/actions.html")

    await page.locator("#submit").click()
    assert await page.locator("#status").inner_text() == "submitted"

    await page.locator("#name").fill("new")
    assert await page.locator("#name").input_value() == "new"
    await page.locator("#color").select_option(value="blue")
    assert await page.locator("#color").input_value() == "blue"

    for key, reported in [("Enter", "Enter"), ("Space", " "), ("Control+a", "a")]:
        await page.locator("#keys").press(key)
        assert await page.locator("#lastkey").text_content() == reported

    assert await page.locator("#later").is_hidden()
    await page.locator("#reveal").click()
    await page.locator("#later").wait_for(state="visible")
    await page.locator("#spinner").wait_for(state="hidden")

    await page.locator("#scrollbox").hover()
    await page.mouse.wheel(0, 100)
    await page.wait_for_function("document.getElementById('scrollbox').scrollTop > 0")

    async with page.expect_download() as pending:
        await page.locator("#download").click()
    saved = tmp_path / "saved"
    await (await pending.value).save_as(saved)
    assert saved.read_text() == "Grounded fixture report\n"

    await page.locator("#next").click()
    await page.wait_for_url("**/next.html")
    assert await page.title() == "Grounded next page"
