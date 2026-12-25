"""Sprint 1 gate: the real session provider and the real action executor together.

``LocalApp`` records every request it receives, so these tests judge mutations from the
server's side and not from what the executor reports. The only fake is the artifact sink,
which has no production implementation and makes no authorization decision.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from uuid import UUID, uuid4

import pytest

import grounded
from grounded.actions import BrowserActionExecutor, PlaywrightTargetResolver
from grounded.browser import (
    BrowserManager,
    BrowserSession,
    BrowserSessionConfig,
    ResolvedTarget,
    ScopedSessionProvider,
)
from grounded.errors import ErrorCategory, SessionUnavailableError, UnauthorizedSessionError
from grounded.models import (
    ActionExecutionStatus,
    ActionResult,
    ActionType,
    AgentAction,
    AssertionResult,
    AssertionType,
    ElementTarget,
    ExecutionScope,
    ExecutionState,
    ExecutionStatus,
    Observation,
    PostCondition,
    UIElement,
    VerificationResult,
    VerificationStatus,
    is_verified,
    observation_lineage_errors,
    verification_errors,
)
from tests.contracts.session_provider_contract import new_owner
from tests.fakes.artifact_sink import FakeArtifactSink
from tests.integration.test_browser_failures import _chromium_pids

pytestmark = pytest.mark.integration

SUCCEEDED = ActionExecutionStatus.SUCCEEDED
FAILED = ActionExecutionStatus.FAILED
TIMED_OUT = ActionExecutionStatus.TIMED_OUT

NOTE = {"selector": "#note"}
SAVE = {"role": "button", "name": "Save"}

PAGE = b"""<!doctype html>
<title>Notes</title>
<label for="note">Note</label> <input id="note">
<button type="button" onclick="save()">Save</button>
<p id="status">idle</p>
<button class="twin" type="button" onclick="save()">Twin</button>
<button class="twin" type="button" onclick="save()">Twin</button>
<button id="hidden" type="button" onclick="save()" hidden>Hidden</button>
<button id="disabled" type="button" onclick="save()" disabled>Disabled</button>
<div id="plain" onclick="save()">Plain text</div>
<script>
async function save() {
  const note = document.getElementById("note").value;
  document.cookie = "draft=" + note;
  localStorage.setItem("draft", note);
  const response = await fetch("/save", {method: "POST", body: note});
  document.getElementById("status").textContent = response.ok ? "saved" : "rejected";
}
</script>
"""


@dataclass
class LocalApp:
    """A note-taking site. ``/stall`` records the request and then never answers."""

    url: str = ""
    saved: list[str] = field(default_factory=list)
    requests: list[tuple[str, str]] = field(default_factory=list)  # (path, cookies)
    reject_saves: bool = False
    stalled: Event = field(default_factory=Event)
    stop: Event = field(default_factory=Event)


@pytest.fixture
def app() -> Iterator[LocalApp]:
    app = LocalApp()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _record(self) -> None:
            app.requests.append((self.path, self.headers.get("Cookie", "")))

        def do_GET(self) -> None:
            if self.path == "/favicon.ico":
                return self._reply(404)
            self._record()
            if self.path == "/stall":
                app.stalled.set()
                app.stop.wait()
                return None
            return self._reply(200, PAGE)

        def do_POST(self) -> None:
            self._record()
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            if app.reject_saves:
                return self._reply(500)
            app.saved.append(body)
            return self._reply(200)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    app.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield app
    finally:
        app.stop.set()
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
async def manager() -> AsyncIterator[BrowserManager]:
    async with BrowserManager() as manager:
        yield manager


@pytest.fixture
def provider(manager: BrowserManager) -> ScopedSessionProvider:
    return ScopedSessionProvider(manager)


def executor_for(provider: ScopedSessionProvider, scope: ExecutionScope) -> BrowserActionExecutor:
    return BrowserActionExecutor(
        scope=scope,
        sessions=provider,
        targets=PlaywrightTargetResolver(),
        artifacts=FakeArtifactSink(),
    )


def propose(kind: ActionType, **fields: object) -> AgentAction:
    """An action on an arbitrary observation ID. Its result is never presented as verified."""
    condition = PostCondition(
        assertion_type=AssertionType.STATE_CHANGE,
        description="The note is saved",
        expected={"status": "saved"},
    )
    return AgentAction.model_validate(
        {
            "observation_id": uuid4(),
            "action_type": kind,
            "postconditions": [condition],
            **fields,
        }
    )


async def open_page(
    provider: ScopedSessionProvider, app: LocalApp, config: BrowserSessionConfig | None = None
) -> tuple[ExecutionScope, BrowserActionExecutor, BrowserSession]:
    scope = await provider.open_session(new_owner(), config)
    executor = executor_for(provider, scope)
    result = await executor.execute(propose(ActionType.NAVIGATE, value=app.url))
    assert result.status is SUCCEEDED, result
    return scope, executor, await provider.get_session(scope)


async def browser_state(session: BrowserSession) -> list[str | None]:
    state: list[str | None] = await session.page.evaluate(
        "[document.cookie, localStorage.getItem('draft'), document.getElementById('note').value]"
    )
    return state


def assert_refused(result: ActionResult, category: ErrorCategory) -> None:
    assert (result.status, result.error_category) == (FAILED, category), result
    assert result.error
    assert result.evidence == []


# --- authorized execution and isolation --------------------------------------------------


async def test_authorized_actions_run_and_leave_the_other_session_untouched(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    scope, executor, session = await open_page(provider, app)
    _, _, bystander = await open_page(provider, app)

    for action in (
        propose(ActionType.TYPE, target=NOTE, value="alpha"),
        propose(ActionType.CLICK, target=SAVE),
    ):
        result = await executor.execute(action, attempt=2)
        assert result.status is SUCCEEDED
        assert result.error is result.error_category is None
        assert result.action_id == action.action_id
        assert result.execution_id == scope.owner.execution_id
        assert result.attempt == 2
        assert action.created_at <= result.started_at <= result.finished_at
    await session.page.get_by_text("saved", exact=True).wait_for()

    assert app.saved == ["alpha"]
    assert await browser_state(session) == ["draft=alpha", "alpha", "alpha"]
    assert await browser_state(bystander) == ["", None, ""]

    # The origin is the same, so only context isolation keeps the cookie out of this request.
    for page_session, cookies in ((bystander, ""), (session, "draft=alpha")):
        await page_session.page.reload()
        assert app.requests[-1] == ("/", cookies)
    assert await browser_state(bystander) == ["", None, ""]


FORGERIES = ["other_session", "other_tenant", "other_task", "other_execution", "unknown_session"]


def forge(mine: ExecutionScope, victim: ExecutionScope, how: str) -> ExecutionScope:
    if how == "other_session":
        return mine.model_copy(update={"session_id": victim.session_id})
    if how == "unknown_session":
        return victim.model_copy(update={"session_id": uuid4()})
    part = f"{how.removeprefix('other_')}_id"
    owner = victim.owner.model_copy(update={part: getattr(mine.owner, part)})
    return victim.model_copy(update={"owner": owner})


@pytest.mark.parametrize("how", FORGERIES)
async def test_cross_session_execution_is_refused_before_any_effect(
    provider: ScopedSessionProvider, app: LocalApp, how: str
) -> None:
    mine, _, _ = await open_page(provider, app)
    victim_scope, victim_executor, victim = await open_page(provider, app)
    await victim_executor.execute(propose(ActionType.TYPE, target=NOTE, value="victim"))
    state, requests = await browser_state(victim), list(app.requests)

    intruder = executor_for(provider, forge(mine, victim_scope, how))
    for action in (
        propose(ActionType.CLICK, target=SAVE),
        propose(ActionType.TYPE, target=NOTE, value="intruder"),
        propose(ActionType.KEYBOARD_PRESS, value="a"),
        propose(ActionType.NAVIGATE, value=f"{app.url}/intruder"),
        propose(ActionType.WAIT, parameters={"condition": "page_loaded"}),
    ):
        assert_refused(await intruder.execute(action), ErrorCategory.UNAUTHORIZED_SESSION)

    assert await browser_state(victim) == state
    assert victim.page.url == f"{app.url}/"
    assert app.requests == requests
    assert app.saved == []


async def test_released_scope_cannot_reach_the_owners_next_session(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    scope, stale, _ = await open_page(provider, app)
    await provider.close_session(scope)
    fresh_scope = await provider.open_session(scope.owner)
    fresh = await provider.get_session(fresh_scope)
    result = await stale.execute(propose(ActionType.NAVIGATE, value=app.url))
    assert_refused(result, ErrorCategory.UNAUTHORIZED_SESSION)
    assert fresh.page.url == "about:blank"


def test_production_code_has_no_fakes_and_no_default_provider() -> None:
    for source in Path(grounded.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            assert not [n for n in names if {"tests", "fakes", "mock"} & set(n.split("."))], source
    parameters = inspect.signature(BrowserActionExecutor).parameters
    assert set(parameters) == {"scope", "sessions", "targets", "artifacts"}
    assert all(p.default is inspect.Parameter.empty for p in parameters.values())


# --- failures ----------------------------------------------------------------------------


async def test_invalid_targets_are_refused_without_effect(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    _, executor, _ = await open_page(provider, app)
    requests = list(app.requests)
    for target in (
        {"selector": "#missing"},
        {"role": "button", "name": "Twin"},
        {"selector": "#hidden"},
        {"selector": "#disabled"},
        {"element_id": "e1"},
        {"role": "button", "text": "Save"},
    ):
        result = await executor.execute(propose(ActionType.CLICK, target=target))
        assert_refused(result, ErrorCategory.INVALID_TARGET)
    assert app.requests == requests


@pytest.mark.parametrize(
    ("kind", "fields"),
    [
        (ActionType.CLICK, {"target": {"selector": "###["}}),
        (ActionType.TYPE, {"target": {"selector": "#plain"}, "value": "x"}),
    ],
    ids=["malformed_selector", "type_into_plain_element"],
)
async def test_targets_playwright_rejects_are_refused_without_effect(
    provider: ScopedSessionProvider, app: LocalApp, kind: ActionType, fields: dict[str, object]
) -> None:
    _, executor, _ = await open_page(provider, app)
    requests = list(app.requests)
    assert_refused(await executor.execute(propose(kind, **fields)), ErrorCategory.INVALID_TARGET)
    assert app.requests == requests


async def test_session_lost_while_resolving_is_not_blamed_on_the_target(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    scope, _, _ = await open_page(provider, app)
    requests = list(app.requests)

    class LosingResolver(PlaywrightTargetResolver):
        async def resolve(
            self,
            session: BrowserSession,
            target: ElementTarget,
            *,
            observation_id: UUID,
            require_present: bool = True,
        ) -> ResolvedTarget:
            await session.context.close()
            return await super().resolve(
                session, target, observation_id=observation_id, require_present=require_present
            )

    executor = BrowserActionExecutor(
        scope=scope, sessions=provider, targets=LosingResolver(), artifacts=FakeArtifactSink()
    )
    result = await executor.execute(propose(ActionType.CLICK, target=SAVE))
    assert_refused(result, ErrorCategory.SESSION_UNAVAILABLE)
    assert app.requests == requests


async def test_timeouts_are_bounded_and_admit_a_possible_effect(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    config = BrowserSessionConfig(operation_timeout_ms=1_000)
    _, executor, _ = await open_page(provider, app, config)
    wait = propose(
        ActionType.WAIT,
        target={"selector": "#missing"},
        parameters={"condition": "element_visible", "timeout_ms": 200},
    )
    stall = propose(ActionType.NAVIGATE, value=f"{app.url}/stall")
    for action, limit in ((wait, 0.2), (stall, 1.0)):
        result = await executor.execute(action)
        assert (result.status, result.error_category) == (TIMED_OUT, None)
        assert result.error
        assert (result.finished_at - result.started_at).total_seconds() < limit + 5
    # The server did receive it: a timeout must never be read as "nothing happened".
    assert [path for path, _ in app.requests].count("/stall") == 1

    result = await executor.execute(propose(ActionType.NAVIGATE, value=app.url))
    assert result.status is SUCCEEDED


async def test_disconnected_browser_refuses_new_actions(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    _, executor, session = await open_page(provider, app)
    requests = list(app.requests)
    browser = session.context.browser
    assert browser is not None
    await browser.close()
    result = await executor.execute(propose(ActionType.CLICK, target=SAVE))
    assert_refused(result, ErrorCategory.SESSION_UNAVAILABLE)
    assert app.requests == requests


@pytest.mark.parametrize("lost", ["browser_disconnected", "session_released"])
async def test_session_lost_mid_action_is_an_uncertain_failure(
    provider: ScopedSessionProvider, app: LocalApp, lost: str
) -> None:
    scope, executor, session = await open_page(provider, app)
    stall = propose(ActionType.NAVIGATE, value=f"{app.url}/stall")
    running = asyncio.create_task(executor.execute(stall))
    assert await asyncio.to_thread(app.stalled.wait, 10)
    if lost == "session_released":
        await provider.close_session(scope)
    else:
        browser = session.context.browser
        assert browser is not None
        await browser.close()
    async with asyncio.timeout(10):
        result = await running
    assert (result.status, result.error_category) == (FAILED, None)
    assert app.url not in (result.error or "")


# --- execution is not verification -------------------------------------------------------


async def observe(session: BrowserSession) -> Observation:
    """Record the page's real status line. Perception is not implemented."""
    text = await session.page.locator("#status").inner_text()
    return Observation(
        session_id=session.session_id,
        source="integration-test-dom-read",
        url=session.page.url,
        elements=[UIElement(element_id="status", text=text)],
    )


def judge(action: AgentAction, result: ActionResult, after: Observation) -> VerificationResult:
    """Compare the observation with the postcondition. Ignores what the executor reported."""
    [condition] = action.postconditions
    passed = after.elements[0].text == condition.expected["status"]
    status = VerificationStatus.PASSED if passed else VerificationStatus.FAILED
    return VerificationResult(
        action_id=action.action_id,
        execution_id=result.execution_id,
        attempt=result.attempt,
        status=status,
        assertion_results=[
            AssertionResult(
                postcondition_id=condition.postcondition_id,
                status=status,
                observation_id=after.observation_id,
            )
        ],
    )


@pytest.mark.parametrize("rejected", [True, False])
async def test_only_independent_evidence_decides_the_outcome(
    provider: ScopedSessionProvider, app: LocalApp, rejected: bool
) -> None:
    app.reject_saves = rejected
    scope, executor, session = await open_page(provider, app)
    before = await observe(session)
    action = propose(ActionType.CLICK, target=SAVE, observation_id=before.observation_id)
    assert observation_lineage_errors(scope, action, before) == []

    result = await executor.execute(action)
    # The click itself worked in both cases, including the one where nothing was saved.
    assert result.status is SUCCEEDED

    unassessed = VerificationResult(
        action_id=action.action_id,
        execution_id=result.execution_id,
        status=VerificationStatus.INCONCLUSIVE,
    )
    await session.page.get_by_text("rejected" if rejected else "saved", exact=True).wait_for()
    after = await observe(session)
    assert not is_verified(action, result, before, after, unassessed)

    verdict = judge(action, result, after)
    assert len(app.saved) == (0 if rejected else 1)
    assert is_verified(action, result, before, after, verdict) is not rejected
    if not rejected:
        assert verification_errors(action, result, before, before, verdict)  # Stale evidence.


async def test_executor_makes_no_task_level_claim(
    provider: ScopedSessionProvider, app: LocalApp
) -> None:
    _, executor, _ = await open_page(provider, app)
    result = await executor.execute(propose(ActionType.CLICK, target=SAVE))
    assert type(result) is ActionResult
    claims = {"verified", "outcome", "task", "completed", "postcondition", "assertion"}
    assert not [name for name in ActionResult.model_fields if claims & set(name.split("_"))]

    state = ExecutionState(task_id=uuid4())
    for step in (ExecutionStatus.OBSERVING, ExecutionStatus.PLANNING, ExecutionStatus.EXECUTING):
        state = state.transition(step)
    assert not state.can_transition(ExecutionStatus.COMPLETED)


# --- cleanup -----------------------------------------------------------------------------


async def test_all_browser_resources_are_released(app: LocalApp) -> None:
    tasks = asyncio.all_tasks()
    assert _chromium_pids() == []
    async with BrowserManager() as manager:
        provider = ScopedSessionProvider(manager)
        released_scope, _, released = await open_page(provider, app)
        kept_scope, kept_executor, kept = await open_page(provider, app)
        assert _chromium_pids()

        await provider.close_session(released_scope)
        assert released.closed and released.page.is_closed()
        assert not kept.closed
        with pytest.raises(UnauthorizedSessionError):
            await provider.get_session(released_scope)

    # Shutdown closes the session that was never released, and its executor stays refused.
    assert kept.closed and kept.page.is_closed()
    with pytest.raises(SessionUnavailableError):
        await provider.get_session(kept_scope)
    result = await kept_executor.execute(propose(ActionType.CLICK, target=SAVE))
    assert_refused(result, ErrorCategory.SESSION_UNAVAILABLE)
    await provider.close_session(kept_scope)

    async with asyncio.timeout(10):
        while _chromium_pids() or asyncio.all_tasks() - tasks:
            await asyncio.sleep(0.05)
