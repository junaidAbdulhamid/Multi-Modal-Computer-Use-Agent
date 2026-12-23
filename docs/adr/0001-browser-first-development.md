# ADR 0001: Browser-first development

**Status:** Accepted

## Context
Grounded must eventually support browsers and desktops. Building both at once would multiply scope before the core contracts are proven.

## Decision
Target the browser first. `EnvironmentType` includes `BROWSER` and `DESKTOP`. Contracts and interfaces stay environment-independent so a desktop environment can implement the same `Environment` protocol later.

Module 1.2 uses async Playwright to launch sandboxed Chromium. A manager owns the runtime, browser process and process-local, non-durable registry. Each session owns its context and pages. Browser contexts separate browsing state and share a process. Hardened tenant isolation requires additional controls.

## Consequences
- Browser concepts (URL, DOM, accessibility tree) appear in contracts as optional observation data, not as hard requirements of the protocol.
- The browser session manager handles lifecycle and allocation. The `Environment` adapter is planned for when observations are available.
- Desktop support is planned, not implemented.
