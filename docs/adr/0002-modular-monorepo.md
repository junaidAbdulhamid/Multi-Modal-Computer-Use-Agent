# ADR 0002: Modular monorepo architecture

**Status:** Accepted

## Context
The system will grow into perception, grounding, execution, verification, skills and recovery. Splitting into services or repositories now would add operational cost without benefit.

## Decision
Use a single repository and a single installable package (`grounded`) with small modules: `models` for contracts and `interfaces` for protocols. Domain models do not import infrastructure. Dependencies are added only when a module needs them; Module 1.1 depends only on Pydantic.

## Consequences
- One toolchain (pytest, Ruff, Mypy) covers everything.
- Module boundaries are enforced by convention and review; they can be split into separate packages later if needed.
- No microservices or agent frameworks are introduced.
