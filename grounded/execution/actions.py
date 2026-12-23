"""Playwright operations over a session already authorized by the provider."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, cast
from uuid import UUID

from playwright.async_api import Locator

from grounded.browser import BrowserSession, ResolvedTarget
from grounded.errors import AmbiguousTargetError, InvalidTargetError, TargetNotFoundError
from grounded.interfaces import ArtifactSink
from grounded.models import (
    ActionType,
    AgentAction,
    ArtifactRef,
    ElementTarget,
    ExecutionScope,
    ScrollDirection,
    ScrollParameters,
    WaitCondition,
    WaitParameters,
)

SUPPORTED_ACTIONS = frozenset(
    {
        ActionType.NAVIGATE,
        ActionType.CLICK,
        ActionType.TYPE,
        ActionType.SELECT,
        ActionType.SCROLL,
        ActionType.KEYBOARD_PRESS,
        ActionType.WAIT,
        ActionType.DOWNLOAD,
    }
)


class PlaywrightTargetResolver:
    """Resolve explicit identifiers on the session's initial page without waiting."""

    async def resolve(
        self,
        session: BrowserSession,
        target: ElementTarget,
        *,
        observation_id: UUID,
        require_present: bool = True,
    ) -> ResolvedTarget:
        page = session.page
        if target.element_id is not None:
            raise InvalidTargetError("Observation element IDs cannot be resolved")
        if target.selector is not None and target.role is target.name is target.text is None:
            locator = page.locator(target.selector)
        elif target.role is not None and target.selector is target.text is None:
            # Playwright validates role names at runtime. Its Literal is not publicly exported.
            locator = page.get_by_role(target.role, name=target.name, exact=True)  # type: ignore[arg-type]
        elif target.text is not None and target.selector is target.role is target.name is None:
            locator = page.get_by_text(target.text, exact=True)
        else:
            raise InvalidTargetError("Target must use one supported identifier strategy")

        count = await locator.count()
        if count > 1:
            raise AmbiguousTargetError("Target matches multiple elements")
        if count == 0 and require_present:
            raise TargetNotFoundError("Target matches no elements")
        return ResolvedTarget(locator)


async def require_actionable(action: AgentAction, locator: Locator) -> None:
    """Reject known pre-dispatch failures. Playwright checks actionability again as needed."""
    if action.action_type is ActionType.WAIT:
        return
    if not await locator.is_visible():
        raise InvalidTargetError("Target is hidden or detached")
    if action.action_type is not ActionType.SCROLL and not await locator.is_enabled():
        raise InvalidTargetError("Target is disabled")
    if action.action_type is ActionType.TYPE and not await locator.is_editable():
        raise InvalidTargetError("Target is not editable")


_SCROLL_DELTAS = {
    ScrollDirection.UP: (0, -1),
    ScrollDirection.DOWN: (0, 1),
    ScrollDirection.LEFT: (-1, 0),
    ScrollDirection.RIGHT: (1, 0),
}


async def perform(
    action: AgentAction,
    session: BrowserSession,
    locator: Locator | None,
    scope: ExecutionScope,
    artifacts: ArtifactSink,
) -> ArtifactRef | None:
    """Perform one operation. Session Playwright defaults apply outside explicit waits."""
    page = session.page
    match action.action_type:
        case ActionType.NAVIGATE:
            await page.goto(cast(str, action.value), wait_until="load")
        case ActionType.CLICK:
            await cast(Locator, locator).click(button="left")
        case ActionType.TYPE:
            await cast(Locator, locator).fill(cast(str, action.value))
        case ActionType.SELECT:
            await cast(Locator, locator).select_option(value=cast(str, action.value))
        case ActionType.KEYBOARD_PRESS:
            key = cast(str, action.value)
            if locator is None:
                await page.keyboard.press(key)
            else:
                await locator.press(key)
        case ActionType.SCROLL:
            scroll = cast(ScrollParameters, action.parameters)
            dx, dy = _SCROLL_DELTAS[scroll.direction]
            delta = (dx * scroll.amount_px, dy * scroll.amount_px)
            if locator is None:
                await page.evaluate(
                    "([x, y]) => window.scrollBy({left: x, top: y, behavior: 'instant'})", delta
                )
            else:
                await locator.evaluate(
                    "(element, [x, y]) => element.scrollBy({left: x, top: y, behavior: 'instant'})",
                    delta,
                )
        case ActionType.WAIT:
            wait = cast(WaitParameters, action.parameters)
            if wait.condition is WaitCondition.PAGE_LOADED:
                await page.wait_for_load_state("load", timeout=wait.timeout_ms)
            else:
                state: Literal["visible", "hidden"] = (
                    "visible" if wait.condition is WaitCondition.ELEMENT_VISIBLE else "hidden"
                )
                await cast(Locator, locator).wait_for(state=state, timeout=wait.timeout_ms)
        case ActionType.DOWNLOAD:
            with TemporaryDirectory(prefix="grounded-download-") as directory:
                source = Path(directory) / "download"
                async with page.expect_download() as pending:
                    await cast(Locator, locator).click(button="left")
                download = await pending.value
                await download.save_as(source)
                return await artifacts.store(scope, source)
    return None
