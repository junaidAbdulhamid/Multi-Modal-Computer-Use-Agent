"""Capture a screenshot from a local fixture using a managed Chromium session."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from grounded.browser import BrowserManager


async def capture(output: Path) -> None:
    with TemporaryDirectory(prefix="grounded-fixture-") as directory:
        fixture = Path(directory) / "fixture.html"
        fixture.write_text(
            "<title>Grounded browser example</title><h1>Hello from Grounded</h1>",
            encoding="utf-8",
        )
        async with BrowserManager() as manager:
            session = await manager.create_session()
            await session.page.goto(fixture.as_uri())
            await session.page.get_by_role("heading", name="Hello from Grounded").wait_for()
            await session.page.screenshot(path=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Output image path (.png, .jpg)")
    output = parser.parse_args().output
    if output.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        parser.error("output must end in .png, .jpg or .jpeg")
    asyncio.run(capture(output))
