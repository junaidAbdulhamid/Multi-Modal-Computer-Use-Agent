# ADR 0001: Browser-first development

**Status:** Accepted

## Context
Grounded must eventually support browsers and desktops. Building both at once would multiply scope before the core contracts are proven.

## Decision
Target the browser first. `EnvironmentType` includes `BROWSER` and `DESKTOP`, but only browser behavior is designed for in detail. Contracts and interfaces stay environment-independent so a desktop environment can implement the same `Environment` protocol later.

## Consequences
- Browser concepts (URL, DOM, accessibility tree) appear in contracts as optional observation data, not as hard requirements of the protocol.
- No concrete browser code exists in Module 1.1.
- Desktop support is planned, not implemented.
