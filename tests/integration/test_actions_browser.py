import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.async_api import Route

from grounded.actions import BrowserActionExecutor, PlaywrightTargetResolver
from grounded.browser import BrowserSession, TargetResolver
from grounded.errors import InvalidTargetError
from grounded.models import (
    ActionResult,
    ActionType,
    AgentAction,
    ArtifactRef,
    AssertionType,
    ExecutionScope,
    PostCondition,
    SessionOwner,
)
from grounded.models.execution import ActionExecutionStatus
from tests.contracts.target_resolver_contract import TargetResolverContract
from tests.fakes.artifact_sink import FakeArtifactSink
from tests.fakes.session_provider import FakeSessionProvider

pytestmark = pytest.mark.integration


class TestPlaywrightTargetResolver(TargetResolverContract):
    @pytest.fixture
    def resolver(self) -> TargetResolver:
        return PlaywrightTargetResolver()


@pytest.fixture
def executor(browser_session: BrowserSession) -> tuple[BrowserActionExecutor, FakeArtifactSink]:
    provider = FakeSessionProvider()
    owner = SessionOwner(tenant_id=uuid4(), task_id=uuid4(), execution_id=uuid4())
    scope = provider.register(owner, browser_session)
    artifacts = FakeArtifactSink()
    return BrowserActionExecutor(
        scope=scope, sessions=provider, targets=PlaywrightTargetResolver(), artifacts=artifacts
    ), artifacts


def proposal(kind: ActionType, **fields: object) -> AgentAction:
    return AgentAction.model_validate(
        {
            "action_type": kind,
            "observation_id": uuid4(),
            "postconditions": [
                PostCondition(
                    assertion_type=AssertionType.STATE_CHANGE,
                    description="The requested outcome has not been verified",
                    expected={"status": "unverified"},
                )
            ],
            **fields,
        }
    )


async def succeeded(
    executor: BrowserActionExecutor, kind: ActionType, **fields: object
) -> ActionResult:
    result = await executor.execute(proposal(kind, **fields))
    assert result.status is ActionExecutionStatus.SUCCEEDED, result
    return result


async def test_navigation_click_fill_select_and_keyboard(
    browser_session: BrowserSession,
    executor: tuple[BrowserActionExecutor, FakeArtifactSink],
    fixture_site: str,
) -> None:
    run, _ = executor
    page = browser_session.page
    await succeeded(run, ActionType.NAVIGATE, value=f"{fixture_site}/actions.html")
    await succeeded(run, ActionType.CLICK, target={"role": "button", "name": "Submit"})
    assert await page.locator("#status").inner_text() == "submitted"
    await succeeded(run, ActionType.TYPE, target={"selector": "#name"}, value="replacement")
    assert await page.locator("#name").input_value() == "replacement"
    await succeeded(run, ActionType.SELECT, target={"selector": "#color"}, value="blue")
    assert await page.locator("#color").input_value() == "blue"
    await succeeded(run, ActionType.KEYBOARD_PRESS, target={"selector": "#keys"}, value="Enter")
    assert await page.locator("#lastkey").inner_text() == "Enter"
    await succeeded(run, ActionType.KEYBOARD_PRESS, value="ArrowDown")
    assert await page.locator("#lastkey").inner_text() == "ArrowDown"
    await succeeded(run, ActionType.CLICK, target={"text": "Next page"})
    assert page.url == f"{fixture_site}/next.html"
    await succeeded(run, ActionType.NAVIGATE, value=f"{fixture_site}/404.html")
    assert page.url == f"{fixture_site}/404.html"


async def test_scroll_condition_wait_and_download(
    browser_session: BrowserSession,
    executor: tuple[BrowserActionExecutor, FakeArtifactSink],
    fixture_site: str,
) -> None:
    run, artifacts = executor
    page = browser_session.page
    await succeeded(run, ActionType.NAVIGATE, value=f"{fixture_site}/actions.html")
    await succeeded(run, ActionType.WAIT, parameters={"condition": "page_loaded"})
    await succeeded(
        run,
        ActionType.SCROLL,
        target={"selector": "#scrollbox"},
        parameters={"direction": "down", "amount_px": 70},
    )
    assert await page.locator("#scrollbox").evaluate("(element) => element.scrollTop") == 70
    await succeeded(run, ActionType.SCROLL, parameters={"direction": "down", "amount_px": 85})
    assert await page.evaluate("window.scrollY") == 85
    await succeeded(run, ActionType.CLICK, target={"selector": "#reveal"})
    for condition, selector in (
        ("element_visible", "#later"),
        ("element_hidden", "#spinner"),
        ("element_hidden", "#missing"),
    ):
        await succeeded(
            run,
            ActionType.WAIT,
            target={"selector": selector},
            parameters={"condition": condition, "timeout_ms": 2000},
        )

    result = await succeeded(run, ActionType.DOWNLOAD, target={"selector": "#download"})
    [reference] = result.evidence
    assert reference.sha256
    _, body = artifacts.stored[reference.uri]
    assert body == (Path(__file__).parents[1] / "fixtures/html/report.txt").read_bytes()


async def test_browser_timeouts(
    browser_session: BrowserSession,
    executor: tuple[BrowserActionExecutor, FakeArtifactSink],
    fixture_site: str,
) -> None:
    run, _ = executor
    page = browser_session.page
    await succeeded(run, ActionType.NAVIGATE, value=f"{fixture_site}/actions.html")
    wait = await run.execute(
        proposal(
            ActionType.WAIT,
            target={"selector": "#missing"},
            parameters={"condition": "element_visible", "timeout_ms": 100},
        )
    )
    assert wait.status is ActionExecutionStatus.TIMED_OUT
    assert wait.error_category is None

    page.set_default_timeout(150)
    result = await run.execute(
        proposal(
            ActionType.SELECT,
            target={"selector": "#color"},
            value="unknown",
        )
    )
    assert result.status is ActionExecutionStatus.TIMED_OUT
    assert result.error_category is None

    release = asyncio.Event()

    async def hold(route: Route) -> None:
        await release.wait()
        await route.fulfill(body="late response")

    url = f"{fixture_site}/slow"
    await page.route(url, hold)
    try:
        result = await run.execute(proposal(ActionType.NAVIGATE, value=url))
        assert result.status is ActionExecutionStatus.TIMED_OUT
        assert result.error_category is None
    finally:
        release.set()
        await page.unroute_all(behavior="wait")


async def test_failed_download_storage_cleans_source_without_refusal_category(
    browser_session: BrowserSession, fixture_site: str
) -> None:
    attempts: list[Path] = []

    class RefusingSink:
        async def store(
            self, scope: ExecutionScope, source: Path, *, content_type: str | None = None
        ) -> ArtifactRef:
            assert source.is_file()
            attempts.append(source)
            raise InvalidTargetError("storage detail must not enter the result")

    provider = FakeSessionProvider()
    owner = SessionOwner(tenant_id=uuid4(), task_id=uuid4(), execution_id=uuid4())
    scope = provider.register(owner, browser_session)
    run = BrowserActionExecutor(
        scope=scope, sessions=provider, targets=PlaywrightTargetResolver(), artifacts=RefusingSink()
    )
    await succeeded(run, ActionType.NAVIGATE, value=f"{fixture_site}/actions.html")
    result = await run.execute(proposal(ActionType.DOWNLOAD, target={"selector": "#download"}))
    assert result.status is ActionExecutionStatus.FAILED
    assert result.error_category is None
    assert result.evidence == []
    assert result.error == "Browser action failed after dispatch began"
    [source] = attempts
    assert not source.parent.exists()
