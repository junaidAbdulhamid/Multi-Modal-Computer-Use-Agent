# ADR 0006: Scoped sessions and categorized action refusals

**Status:** Proposed

## Context
Browser isolation and browser actions will be built in parallel. They need a shared way to authorize session access, resolve targets and report refusals, without changing the existing `ActionExecutor` protocol or putting Playwright types in domain models.

## Decision
- A session belongs to one tenant, task and execution. `ExecutionScope` pairs that owner with a session ID. These values are identifiers, not credentials.
- The scope is bound when an executor is constructed. `AgentAction` is an untrusted proposal, so it never carries scope.
- `SessionProvider` and `TargetResolver` live in `grounded.browser` because they return Playwright-backed objects. Scope, errors and action parameters stay environment-independent.
- Unknown and foreign sessions raise the same error, so callers cannot probe for sessions.
- `ActionResult.error_category` is set only when nothing was dispatched. Recovery can then tell a safe refusal from an uncertain effect.
- `SCROLL` and `WAIT` take typed parameters instead of encoding them in `value`. `WAIT` accepts observable conditions only.
- Stray action inputs are rejected, so an executor never silently ignores one.

## Consequences
- Existing callers of `execute(action)` are unaffected. `ActionResult` and `AgentAction` each gain one optional field.
- Actions that carried an unused `value` or `target`, or a `KEYBOARD_PRESS` value that is not a key name, previously validated and are now rejected.
- Retrying in a new execution requires a new session.
- Authentication, domain policy and side-effect authorization remain unimplemented.
