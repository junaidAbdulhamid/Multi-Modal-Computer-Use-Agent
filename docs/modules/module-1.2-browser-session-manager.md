# Module 1.2: Browser Session Manager

<<<<<<< HEAD
**Status:** Planned (not implemented)
**Build sequencing:** Can be developed in parallel with [Module 1.1](module-1.1-core-contracts.md). Final integration and acceptance depend on reconciling against Module 1.1's completed contracts, interfaces, tests and ADRs.
=======
**Status:** Implemented and verified
**Depends on:** [Module 1.1](module-1.1-core-contracts.md) (core contracts, interfaces, tests and ADRs)
>>>>>>> module1.2
**Next module:** Module 1.3 must not start without explicit authorization.

This document records the scope and acceptance criteria for Module 1.2. It follows [AGENTS.md](../../AGENTS.md).

## 1. Before you start

Read `AGENTS.md` and the current Module 1.1 work before implementing. Module 1.2 development may proceed alongside Module 1.1, using its current contracts and interfaces as the working baseline. Once Module 1.1 is complete, reconcile any changes to those contracts, interfaces, tests or ADRs before final integration and acceptance. Preserve the established architectural boundaries.

## 2. Objective

Implement asynchronous Chromium browser lifecycle management and browser session allocation using Playwright.

This is **infrastructure only**. Do not implement agent reasoning, perception, grounding, verification, skill replay or Temporal.

## 3. Files

| Path | Purpose |
|------|---------|
| `grounded/browser/__init__.py` | Public exports for the browser package |
| `grounded/browser/config.py` | `BrowserConfig` and `BrowserSessionConfig` |
| `grounded/browser/errors.py` | Typed exceptions |
| `grounded/browser/session.py` | `BrowserSession` runtime object |
| `grounded/browser/manager.py` | `BrowserManager` |
| `tests/unit/test_browser_config.py` | Config validation tests |
| `tests/unit/test_browser_manager.py` | Manager and session tests using mocks |
| `tests/integration/test_browser_manager.py` | Tests against real headless Chromium |
| `examples/browser_session.py` | Standalone example |

Also update `pyproject.toml`, the README and the relevant ADRs.

## 4. Requirements

### 4.1 BrowserConfig and BrowserSessionConfig

- Pydantic v2 contracts that use the existing `GroundedModel`.
- Validate:
  - headless mode
  - maximum session capacity
  - launch timeout
  - viewport
  - locale
  - timezone
  - operation timeout
- Keep browser-level settings (`BrowserConfig`) separate from session-level settings (`BrowserSessionConfig`).

### 4.2 BrowserSession

- A runtime object that holds:
  - a UUID
  - the Playwright `BrowserContext`
  - the initial `Page`
  - a UTC creation timestamp
- Use a dataclass or an equivalent runtime abstraction. It is **not** a serialized domain model.
- Closure is asynchronous and idempotent.
- Concurrent close operations are protected.
- Resource ownership is clearly defined and documented. For example, the session owns its context and pages, and the manager owns the Playwright runtime and the browser process.

### 4.3 BrowserManager

The manager owns the Playwright runtime and the Chromium process.

Operations:

- `start()`
- `create_session()`
- `get_session()`
- `close_session()`
- `shutdown()`

Behavior:

- Keeps an in-memory UUID-to-session registry.
- Enforces a configurable session capacity.
- Uses async locks to prevent concurrent lifecycle and allocation races.
- Supports use as an asynchronous context manager.
- Detects disconnected browsers.
- Handles partial initialization failures without leaking resources.
- Attempts cleanup of all resources even when individual cleanup operations fail.
- Defines and tests cancellation and cleanup behavior.
- Raises typed exceptions for:
  - unavailable browsers
  - missing sessions
  - capacity exhaustion
- Does not silently swallow infrastructure failures.

## 5. Architectural constraints

- Browser handles must not enter serialized domain contracts.
- No LLM or agent framework dependencies.
- No FastAPI, Temporal, database or frontend implementation.
- Do not introduce browser pooling or distributed session management yet.
- Do not claim that browser contexts provide hardened tenant isolation.
- Document that the session registry is **process-local and non-durable**.
- Preserve the `Environment` protocol from Module 1.1. The complete adapter is implemented later, when observation infrastructure is available.
- Do not bypass browser security protections.

## 6. Tests

Cover:

- [x] Browser startup and shutdown
- [x] Repeated lifecycle operations (double start, double shutdown, close after shutdown)
- [x] Session creation, retrieval and closure
- [x] Capacity limits
- [x] Concurrent allocation
- [x] Unique session IDs
- [x] Partial initialization failures
- [x] Browser disconnection
- [x] Cancellation
- [x] Cleanup after exceptions

Test strategy:

- **Unit tests** use mocks. No real browser.
- **Integration tests** use actual headless Chromium and local HTML fixtures. No external websites.

## 7. Example

Add `examples/browser_session.py`, a standalone script that demonstrates:

1. Browser startup
2. Session allocation
3. Navigation (to a local fixture)
4. Screenshot capture
5. Cleanup

## 8. Acceptance criteria

All of these must pass before the module is declared complete:

```bash
pytest -v
ruff check .
ruff format --check .
mypy grounded
```

Install Chromium with `playwright install --no-shell chromium`.

## 9. Final report

Report:

1. Actual test results
2. Changed files
3. Architectural decisions
4. Known limitations
5. Blockers

Do not fabricate results. Do not commit changes. Do not proceed to Module 1.3 without authorization.

## 10. Implementation checklist

<<<<<<< HEAD
- [ ] Read `AGENTS.md` and the Module 1.1 code, tests and ADRs
- [ ] Develop in parallel with Module 1.1 where possible; reconcile against its completed contracts, interfaces, tests and ADRs before final integration
- [ ] `grounded/browser/config.py`
- [ ] `grounded/browser/errors.py`
- [ ] `grounded/browser/session.py`
- [ ] `grounded/browser/manager.py`
- [ ] `grounded/browser/__init__.py`
- [ ] Unit tests (config and manager)
- [ ] Integration tests with local HTML fixtures
- [ ] `examples/browser_session.py`
- [ ] `pyproject.toml` updated (Playwright dependency, integration test marker)
- [ ] README updated
- [ ] Relevant ADRs updated
- [ ] `pytest`, `ruff check`, `ruff format --check`, `mypy grounded` all green
- [ ] Final report delivered
=======
- [x] Read `AGENTS.md` and the Module 1.1 code, tests and ADRs
- [x] `grounded/browser/config.py`
- [x] `grounded/browser/errors.py`
- [x] `grounded/browser/session.py`
- [x] `grounded/browser/manager.py`
- [x] `grounded/browser/__init__.py`
- [x] Unit tests (config and manager)
- [x] Integration tests with local HTML fixtures
- [x] `examples/browser_session.py`
- [x] `pyproject.toml` updated (Playwright dependency, integration test marker)
- [x] README updated
- [x] Relevant ADRs updated
- [x] `pytest`, `ruff check`, `ruff format --check`, `mypy grounded` all green
>>>>>>> module1.2
