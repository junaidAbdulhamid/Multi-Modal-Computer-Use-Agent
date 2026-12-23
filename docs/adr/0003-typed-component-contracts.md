# ADR 0003: Typed component contracts

**Status:** Accepted

## Context
LLM output, web pages and tool responses are untrusted. Components must exchange data that is validated at the boundary and must be swappable.

## Decision
- All data contracts derive from `GroundedModel` (Pydantic v2): models are frozen (including collection fields, except `TaskRequest.parameters`) and unknown fields are rejected.
- Identifiers are UUIDs; timestamps are timezone-aware and normalized to UTC; categories are enums; free-form data is JSON-compatible.
- Screenshots, DOM snapshots and accessibility snapshots are `ArtifactRef` references, never inline payloads.
- Components are defined as `typing.Protocol` (`Environment`, `ActionExecutor`, `Verifier`) with async I/O methods and no dependency on concrete implementations.
- Browser and session configuration use `GroundedModel`. Playwright browser, context and page handles stay in runtime objects within the browser infrastructure package.
- Inputs are bounded and hardened: strict bool/int/float fields (no lax coercion), finite numbers only, length caps, no control characters, hostname-only `allowed_domains`, an allowlist of artifact URI schemes (no `file://`, no `..`), a NAVIGATE allowlist (`http`/`https` with a host and no credentials, or `about:blank`; no backslashes or control characters), and a bounded state history.
- `model_copy` re-validates, so `update=` cannot bypass invariants.
- Side-effect classes (default `UNKNOWN`) and execution constraints are declarations; they are not authorization policy.

## Consequences
- Malformed or unsupported proposals fail at construction, before any execution.
- Implementations can be replaced without changing consumers.
- Enforcement of declarations (authorization, limits) is future work.
