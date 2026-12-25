# Sprint 1 Contract Manifest

**Status:** Approved and frozen. Amended 2026-12-25; see [section 10](#10-approved-amendments).
**Covers:** Module 1.3 (Isolated Browser Contexts, Claude Code) and Module 1.4 (Browser Action Primitives, Codex).
**Rationale:** [ADR 0006](../adr/0006-scoped-sessions-and-action-refusals.md)

Both modules are implemented. This document defines only what they share.

## 1. File ownership

### Frozen: neither agent may edit without approval

| Path | Contents |
|---|---|
| `grounded/errors.py` | Error categories and exceptions |
| `grounded/models/**` | Domain contracts |
| `grounded/interfaces/**` | Executor, artifact sink, environment and verifier protocols |
| `grounded/browser/provider.py` | `SessionProvider` |
| `grounded/browser/targets.py` | `TargetResolver`, `ResolvedTarget` |
| `tests/conftest.py`, `tests/fakes/**`, `tests/contracts/**`, `tests/fixtures/**` | Shared test support |
| `pyproject.toml`, `README.md`, `AGENTS.md`, `CLAUDE.md`, `docs/contracts/**`, existing ADRs | Shared configuration and documentation |

Check for changes from the repository root. No output other than `OK` lines means nothing drifted:

```bash
shasum -a 256 -c docs/contracts/sprint-1.sha256
```

### Module 1.3 (Claude Code)

- `grounded/browser/`, except the two frozen files. Existing exports in `__init__.py` must stay.
- `tests/unit/test_browser_*.py`, `tests/integration/test_browser_*.py`
- `docs/modules/module-1.3-*.md`

`BrowserSession` members `session_id`, `context`, `page`, `closed`, `usable` and `close()` keep their names, types and meaning, because Module 1.4 uses them.

### Module 1.4 (Codex)

- `grounded/execution/`: the implementation
- `grounded/actions/`: the public import path, which only re-exports `grounded.execution`
- `tests/unit/test_actions_*.py`, `tests/integration/test_actions_*.py`
- `docs/modules/module-1.4-*.md`

Module 1.4 must not call `BrowserManager` in production code. Its integration tests may use the shared `browser_session` fixture.

A file not listed here needs approval before either agent creates or edits it.

## 2. Session scope

```python
class SessionOwner(GroundedModel):  # grounded.models
    tenant_id: UUID
    task_id: UUID
    execution_id: UUID


class ExecutionScope(GroundedModel):
    owner: SessionOwner
    session_id: UUID
```

- Scope values are identifiers, **not credentials**. Trusted orchestration builds the scope. It must never come from model output, page content or an `AgentAction`.
- A session has exactly one owner, fixed at allocation. Retries within one execution reuse it; another execution cannot.
- Authentication is not implemented.

## 3. SessionProvider

Implemented by Module 1.3, consumed by Module 1.4.

```python
class SessionProvider(Protocol):  # grounded.browser
    async def get_session(self, scope: ExecutionScope) -> BrowserSession: ...
```

| Situation | Raises |
|---|---|
| Session unknown, released, or any owner field differs | `UnauthorizedSessionError` |
| Owned, but closed, crashed or closing, or the browser is down | `SessionUnavailableError` |

- Ownership is checked first, so a foreign caller cannot learn whether a session exists.
- An owned session that breaks stays owned, and so unavailable, until it is explicitly released.
- `BrowserManagerError` subclasses must not escape. Translate them and chain the cause.
- How sessions are allocated and released is internal to Module 1.3.

## 4. TargetResolver

Implemented by Module 1.4 as a small deterministic resolver. It is not the semantic grounding engine.

```python
@dataclass(frozen=True, slots=True)
class ResolvedTarget:  # grounded.browser
    locator: Locator


class TargetResolver(Protocol):
    async def resolve(
        self,
        session: BrowserSession,
        target: ElementTarget,
        *,
        observation_id: UUID,
        require_present: bool = True,
    ) -> ResolvedTarget: ...
```

A target uses exactly one strategy: `selector` alone, `role` with an optional exact `name`, or exact `text` alone.

| Situation | Raises |
|---|---|
| Any other combination, including any use of `element_id` | `InvalidTargetError` |
| No match, with `require_present=True` | `TargetNotFoundError` |
| More than one match, always | `AmbiguousTargetError` |

- The resolver checks the page as it is now. It does not wait or act.
- Element waits pass `require_present=False`, because the element may not exist yet.
- Pass `action.observation_id` as `observation_id`.
- A Playwright error, for example from a malformed selector, may escape the resolver. The executor categorizes it (section 6).

## 5. Action parameters

`AgentAction` enforces these shapes. Missing, mismatched and stray inputs are all rejected.

| Action | `target` | `value` | `parameters` | Meaning |
|---|---|---|---|---|
| `NAVIGATE` | forbidden | URL | none | Go to the URL and wait for load. An HTTP error page still counts as executed |
| `CLICK` | required | forbidden | none | One left click |
| `TYPE` | required | nonempty text | none | Replace the field's content |
| `SELECT` | required | option value | none | Select by the option's `value` attribute, not its label |
| `SCROLL` | optional | forbidden | `ScrollParameters` | Scroll the target, or the viewport if there is none |
| `KEYBOARD_PRESS` | optional | key or chord | none | Press on the target, or on the focused element |
| `WAIT` | see below | forbidden | `WaitParameters` | Wait for a condition |
| `DOWNLOAD` | required | forbidden | none | Click the target and capture one download |

```python
class ScrollParameters(GroundedModel):
    direction: ScrollDirection  # up, down, left, right
    amount_px: StrictInt  # 1 to 100_000


class WaitParameters(GroundedModel):
    condition: WaitCondition  # element_visible, element_hidden, page_loaded
    timeout_ms: StrictInt = 30_000  # 1 to 300_000
```

- Element conditions require a target. `page_loaded` forbids one. There is no plain sleep.
- Key names look like `Enter`, `ArrowDown`, `F5`, `a` or `Control+a`.
- Actions other than `WAIT` use the session's configured operation timeout.
- All actions run on `session.page`. Popups and additional tabs are out of scope.

## 6. Execution and ActionResult

Implemented by Module 1.4. The scope is bound at construction, so the existing `ActionExecutor.execute(action)` is unchanged.

```python
class BrowserActionExecutor:  # grounded.actions
    def __init__(
        self,
        *,
        scope: ExecutionScope,
        sessions: SessionProvider,
        targets: TargetResolver,
        artifacts: ArtifactSink,
    ) -> None: ...

    async def execute(self, action: AgentAction, *, attempt: int = 1) -> ActionResult: ...
```

It satisfies both `ActionExecutor` and `AttemptAwareExecutor`. Each call:

1. Refuses unsupported action types.
2. Calls `get_session(scope)`. The result is never cached between actions.
3. Resolves the target, if there is one.
4. Performs the action once, with no internal retry.
5. Returns an `ActionResult` with `action_id`, `execution_id=scope.owner.execution_id` and `attempt` set.

| Outcome | `status` | `error_category` |
|---|---|---|
| Performed | `SUCCEEDED` | `None` |
| Refused before dispatch | `FAILED` | The error's category |
| Timed out | `TIMED_OUT` | `None` |
| Failed during or after dispatch, including a session lost mid-action | `FAILED` | `None` |

- **A category guarantees nothing was dispatched.** Without one, a failed or timed-out action may have taken effect, so state must be reconciled before any retry.
- A Playwright error before dispatch is a refusal: `SESSION_UNAVAILABLE` if the session is no longer usable, otherwise `INVALID_TARGET`. A timeout is always `TIMED_OUT` without a category.
- `ActionContractError` becomes a result and is not raised. Cancellation and programming errors propagate.
- `error` must not contain action values, URLs or secrets. Raw Playwright messages can contain them.
- `SUCCEEDED` describes the mechanical action only. The executor never evaluates postconditions.
- The caller runs one action at a time per session.

### Error categories

| `ErrorCategory` | Exceptions in `grounded.errors` |
|---|---|
| `UNAUTHORIZED_SESSION` | `UnauthorizedSessionError` |
| `SESSION_UNAVAILABLE` | `SessionUnavailableError` |
| `INVALID_TARGET` | `InvalidTargetError`, `TargetNotFoundError`, `AmbiguousTargetError` |
| `UNSUPPORTED_ACTION` | `UnsupportedActionError` |

### Downloads

```python
class ArtifactSink(Protocol):  # grounded.interfaces
    async def store(
        self, scope: ExecutionScope, source: Path, *, content_type: str | None = None
    ) -> ArtifactRef: ...
```

The executor saves the download to a temporary file, stores it, puts the returned reference in `ActionResult.evidence` and deletes the temporary file. No production sink exists yet.

## 7. Observation lineage

- Every action names the observation it was planned on (`AgentAction.observation_id`).
- Before execution, the orchestrator calls `observation_lineage_errors(scope, action, observation)`. It checks the observation ID and session. It does not check freshness.
- Executors, resolvers and providers never create an `Observation` or invent an observation ID. An executor reports no post-action observation.
- The post-action observation comes from perception, which is not implemented. `verification_errors` requires it to be new and from the same session. It also rejects refused actions and out-of-order timestamps.
- Until perception exists, tests may build an action with an arbitrary `observation_id`, but must not present the result as verified.

## 8. Shared test support

| Item | Use |
|---|---|
| `FakeSessionProvider` | `register(owner, session)` returns a scope; `release(session_id)` ends ownership |
| `FakeTargetResolver` | Maps registered `ElementTarget` values to CSS selectors |
| `FakeArtifactSink` | Keeps stored bytes in memory |
| `fixture_site` | Loopback base URL serving `actions.html`, `next.html` and `report.txt` |
| `browser_session` | A real Chromium session |
| `SessionProviderContract` | Module 1.3 subclasses this for its provider |
| `TargetResolverContract` | Module 1.4 subclasses this for its resolver |

Fixtures use HTTP because `NAVIGATE` rejects `file://`. Fakes must never be imported from `grounded/`.

## 9. Known gaps

- `ExecutionConstraints.allowed_domains`, redirect policy and side-effect authorization are enforced by neither module as currently scoped.
- `TYPE` cannot clear a field, because an empty value is rejected.

## 10. Approved amendments

Approved on 2026-12-25, after the integration review. `sprint-1.sha256` covers the amended files.

| Path | Change |
|---|---|
| `grounded/models/gate.py` | An action refused before dispatch can never verify. Timestamps must follow the order before, action, after, assertion, verification |
| `grounded/models/action.py`, `grounded/models/observation.py` | A malformed URL or URI gives a fixed error message, because the original could quote credentials |
| `AGENTS.md` | Parallel development rules added |
| `grounded/execution/` | Accepted as the location of the Module 1.4 implementation |
| This manifest | Playwright errors before dispatch are categorized as refusals |
