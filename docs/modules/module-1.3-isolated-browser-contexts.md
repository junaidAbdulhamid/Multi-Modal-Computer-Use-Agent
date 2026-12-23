# Module 1.3: Isolated Browser Contexts

**Status:** Implemented, awaiting approval
**Depends on:** [Module 1.2](module-1.2-browser-session-manager.md), [Sprint 1 contracts](../contracts/sprint-1-manifest.md), [ADR 0006](../adr/0006-scoped-sessions-and-action-refusals.md)

> **Browser contexts provide logical state isolation, not a complete hostile-tenant security boundary.** All contexts share one Chromium process, one OS user and one network identity. A browser exploit, or untrusted code in the Python process, can cross them. Mutually hostile tenants need separate processes, containers or VMs.

## Usage

```python
async with BrowserManager() as manager:
    provider = ScopedSessionProvider(manager)
    scope = await provider.open_session(owner)  # SessionOwner from trusted orchestration
    session = await provider.get_session(scope)  # once per action; do not cache
    await provider.close_session(scope)
```

`ScopedSessionProvider` implements the frozen `SessionProvider`. `BrowserManager` stays the unauthorized, low-level layer: give executors the provider, never the manager.

## Ownership

- Each session belongs to one tenant, task and execution. All of them, and the session ID, must match on retrieval, export and closure.
- Unknown, released and foreign sessions raise the same `UnauthorizedSessionError`.
- An owner has at most one session. A second `open_session` raises `SessionAlreadyAllocatedError` until the first is released, even if the first is broken.
- Every allocation creates a new context. Contexts are never pooled or reused.
- Identifiers are not credentials. Authentication is not implemented.

## Lifecycle

| Event | Owner sees | Capacity |
|---|---|---|
| Closed by `close_session` | `UnauthorizedSessionError` | Freed |
| Context closed directly, or browser disconnected | `SessionUnavailableError` until released | Freed (a disconnected browser needs a manager restart) |
| Initial page closed or crashed | `SessionUnavailableError` until released | Held until released or expired |
| Lifetime reached | `SessionUnavailableError` until released | Freed once the context closes |
| Close failed or timed out | The close error, then `SessionUnavailableError` | Held until the manager shuts down |

- `SessionIsolationConfig.session_lifetime_ms` (default one hour) is a hard limit from allocation, not an idle timeout. Expiry closes the context even during an action. That action then fails without an error category, so its effect must be reconciled.
- Cancelling `open_session` rolls the context back. Cancelling `close_session` once closure has begun still completes the release.
- `open_session` and `close_session` raise `BrowserManagerError` subclasses for infrastructure failures. `get_session` never does.

- `BrowserSessionConfig.max_pages` (default 10) caps open pages per context, including the initial one. Extra pages are closed as soon as they open; a site can still keep trying.
- `launch_timeout_ms` also bounds Playwright driver startup. A driver that finishes starting late is stopped. One that never finishes stays until the Python process exits, because Playwright exposes no handle to it.

## Permissions

Contexts are created with an empty permission list. Chromium then denies geolocation, notifications, camera, microphone and clipboard access instead of prompting. This also applies to sessions created directly through `BrowserManager`. Downloads stay enabled because Module 1.4 needs them.

## Storage state

`export_storage_state(scope)` returns a `BrowserStorageState`. Pass it to `open_session(owner, storage_state=...)` to start another session already signed in.

- Contexts start empty. Import happens only when a trusted caller asks for it.
- Only the exporting tenant can import it. Reuse across that tenant's tasks and executions is allowed.
- It contains live credentials. It stays in memory, is redacted in `repr`, and cannot be pickled or copied. There is no file path or raw JSON import. Persisting it needs an encrypted secret store, which does not exist yet.
- It is a snapshot. Releasing the source session does not revoke it or sign out of the site.
- It covers cookies and local storage. Sites that keep authentication in IndexedDB or session storage will not stay signed in.

## Limitations

- Ownership records are process-local and lost on restart. A record that is never released stays in memory, although its context closes on expiry.
- A `BrowserSession` exposes Playwright objects, which can reach the shared browser. Code that receives one is trusted.
- No domain, redirect or network policy is enforced, so pages can reach the host's network.
- Per-tenant quotas are not implemented. One tenant can use all of the capacity.
