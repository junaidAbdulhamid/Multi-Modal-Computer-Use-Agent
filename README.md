# Grounded

Grounded is multimodal computer-use infrastructure. It is designed to combine DOM, accessibility-tree and visual observations with **independent post-condition verification**. Its long-term goal is to convert verified exploratory agent runs into reusable, parameterized skill graphs that replay with minimal model inference and can be repaired when interfaces change.

> **Status: early foundation.** Modules 1.1 and 1.2 provide core contracts and local Chromium session management.

## Current scope

Implemented:

- Validated Pydantic v2 contracts (`grounded/models/`): tasks, observations, actions, postconditions, verification results, action results and execution state.
- A validated execution state machine with enforced legal transitions and protected terminal states.
- `typing.Protocol` interfaces (`grounded/interfaces/`): `Environment`, `ActionExecutor`, `Verifier`.
- Playwright-based Chromium startup, bounded session allocation, and cleanup (`grounded/browser/`).
- Unit tests and headless Chromium integration tests with local HTML.

Planned capabilities include the browser `Environment` adapter, perception, grounding, LLM providers, the assertion engine, authorization policies, Temporal, persistence, skill compilation and replay, and the frontend.

`side_effect` classifications and `ExecutionConstraints` are **declarations only**. Nothing enforces them yet. Task-completion evidence will be enforced by future orchestration and verification layers; the state machine alone does not prove a task succeeded.

## Setup

Requires Python 3.12+.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
playwright install --no-shell chromium
```

Run the local fixture example with `python examples/browser_session.py /tmp/grounded.png`. Chromium requires a host that supports its sandbox.

## Browser sessions

`BrowserManager` is an async context manager for one Playwright runtime and one local Chromium process. Each `BrowserSession` owns a browser context and its pages. Use `close_session(id)` to release a managed session early or `session.close()` to close it directly. Closing the same session object repeatedly is safe. Manager lookups and closes for inactive IDs raise `SessionNotFoundError`.

The registry is process-local and non-durable. Browser contexts separate browsing state within one process. Hardened tenant isolation requires additional controls. A disconnected browser requires shutdown before restart.

Cancellation while waiting for the manager lock leaves resources untouched. Once a lifecycle operation begins, the manager waits for Playwright to settle and rolls back cancelled acquisitions before returning cancellation. A close failure retains the session's capacity slot until cleanup succeeds. Shutdown attempts each cleanup step and reports failures as an exception group. Lifecycle operations are serialized within one event loop. Launch and page operation timeouts are configurable. Context allocation and teardown await Playwright acknowledgment.

## Testing and checks

```bash
pytest -v
ruff check .
ruff format --check .
mypy grounded
```

Use `pytest -m 'not integration'` for unit tests without Chromium.

## Architectural principles

- **Execution is not verification.** `ActionResult` (what the executor did) and `VerificationResult` (what independent evidence shows) are separate types.
- **Three-valued verification:** `PASSED`, `FAILED`, `INCONCLUSIVE`. A passed assertion must cite an observation or evidence. Only required postconditions decide the status.
- **One success check:** `is_verified` binds a result to the action, execution attempt and a post-action observation. `verification_coverage_errors` alone does not prove success.
- **Immutable contracts:** models are frozen; use `model_copy(update=...)`. `TaskRequest.parameters` is still a mutable dict.
- **Logging validation errors:** use `safe_validation_errors`; raw `.errors()` includes the rejected input.
- **Typed contracts:** strict models (unknown fields rejected, immutable after validation), UUIDs, UTC-aware timestamps, artifact references instead of inline screenshots or snapshots.
- **Models independent of infrastructure;** components talk through protocols.
- **Browser-first,** modular monorepo.

Decisions are recorded in [docs/adr/](docs/adr/). Module specs live in [docs/modules/](docs/modules/). Project rules are in [AGENTS.md](AGENTS.md).
