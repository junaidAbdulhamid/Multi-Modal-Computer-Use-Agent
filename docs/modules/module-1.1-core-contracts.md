# Module 1.1: Project Initialization and Core Contracts

**Status:** Planned (not implemented)
**Next module:** Module 1.2 must not start without explicit approval.

This document is the build brief for Module 1.1. It follows [AGENTS.md](../../AGENTS.md), which holds the persistent project rules. Every capability described here is **planned** until the implementation lands and the acceptance checks pass.

## 1. Project context

Grounded is production-oriented, multimodal computer-use infrastructure. It combines DOM parsing, accessibility trees and vision models with independent post-condition verification.

Its long-term differentiator is converting verified exploratory agent trajectories into reusable, parameterized skill graphs. These run with minimal model inference and are repaired when interfaces change.

The application is built incrementally. This module covers only the foundation described below.

## 2. Objective

Establish the foundational Python repository, validated data contracts, component interfaces, execution state machine and unit testing infrastructure.

### Non-goals

Do not implement any of the following in this module:

- Browser automation
- LLM integration
- Temporal
- Databases
- Skill compilation
- Frontend functionality
- Cloud infrastructure
- The assertion engine (only the contracts for it)
- Authorization policies (side-effect classes and constraints are declarations only)

## 3. Technology requirements

- Python 3.12
- Pydantic v2
- Pytest and pytest-asyncio
- Ruff
- Mypy in strict mode
- `pyproject.toml` for packaging and dependency management
- Modular monorepo architecture

## 4. Repository structure

```text
grounded/
├── grounded/
│   ├── __init__.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── task.py
│   │   ├── observation.py
│   │   ├── action.py
│   │   ├── verification.py
│   │   └── execution.py
│   └── interfaces/
│       ├── __init__.py
│       ├── environment.py
│       ├── executor.py
│       └── verifier.py
├── tests/unit/
├── docs/adr/
├── .gitignore
├── pyproject.toml
└── README.md
```

## 5. Core contracts

### 5.1 Base model

A common Pydantic base model that:

- rejects unknown fields (`extra="forbid"`)
- validates assignment (`validate_assignment=True`)

### 5.2 Field conventions

- UUID identifiers
- Timezone-aware UTC timestamps
- Typed enums
- Explicit optional fields
- JSON-compatible values
- Safe default factories (no shared mutable defaults)
- Screenshots, DOM snapshots and accessibility tree snapshots are **artifact references**, not large inline payloads

### 5.3 Required models

| # | Model | Responsibility |
|---|-------|----------------|
| 1 | `TaskRequest` | A validated request for the agent to accomplish a goal |
| 2 | `ExecutionConstraints` | Declared limits on a task (steps, time, retries, and similar). Declarations only, not enforced policy |
| 3 | `EnvironmentType` | Enum of environment kinds (browser first) |
| 4 | `ExecutionMode` | Enum of execution modes |
| 5 | `Observation` | A point-in-time view of the environment, with provenance and artifact references |
| 6 | `UIElement` | An element seen in an observation |
| 7 | `BoundingBox` | Element geometry |
| 8 | `AgentAction` | A proposed action that references its observation and carries postconditions |
| 9 | `ActionType` | Enum of action kinds |
| 10 | `ElementTarget` | Identifies the element an action applies to |
| 11 | `SideEffectType` | Enum: `READ_ONLY`, `STATE_CHANGING`, `EXTERNAL`, `UNKNOWN`. Declaration only |
| 12 | `PostCondition` | An expected outcome of an action, defined before execution |
| 13 | `AssertionType` | Enum of typed assertion categories |
| 14 | `AssertionResult` | The result of one assertion |
| 15 | `VerificationResult` | Aggregated verification outcome with a status |
| 16 | `VerificationStatus` | Enum: `PASSED`, `FAILED`, `INCONCLUSIVE` |
| 17 | `ActionResult` | What the executor did: mechanical outcome and evidence references only |
| 18 | `ActionExecutionStatus` | Enum for the mechanical result of executing an action |
| 19 | `ExecutionState` | The state of one execution, with a validated transition API |
| 20 | `ExecutionStatus` | Enum of the nine execution states |

## 6. Action validation

Every action must:

- reference its originating observation
- contain at least one required postcondition

| Action type | Element target required | Value required |
|-------------|:-----------------------:|:--------------:|
| `CLICK` | yes | no |
| `TYPE` | yes | yes |
| `SELECT` | yes | yes |
| `DOWNLOAD` | yes | no |
| `NAVIGATE` | no | yes |
| `KEYBOARD_PRESS` | no | yes |

Further rules:

- An `ElementTarget` must contain at least one nonempty identifier. Whitespace-only values count as empty.
- Malformed definitions and unsupported fields are rejected.
- `SideEffectType` defaults to `UNKNOWN`.
- Side-effect classifications and task constraints are **declarations**, not implemented authorization policies.

## 7. Verification contracts

Three distinct outcomes:

- `PASSED`
- `FAILED`
- `INCONCLUSIVE`

**Execution is not verification.** `ActionResult` and `VerificationResult` are separate types. A successful browser interaction must never be read as proof of task completion.

Typed assertion categories:

- URL matching
- Element visibility
- Element absence
- Input values
- Downloaded files
- Network responses
- State changes
- Visual matching

The assertion engine is **not** implemented in this module.

## 8. Execution state machine

States:

`PENDING`, `OBSERVING`, `PLANNING`, `EXECUTING`, `VERIFYING`, `RECOVERING`, `COMPLETED`, `FAILED`, `CANCELLED`

Rules:

- Legal transitions are defined in one explicit table and enforced.
- `COMPLETED`, `FAILED` and `CANCELLED` are terminal and cannot transition to active states.
- Cancellation and failure are allowed from any nonterminal state.
- Status changes go through a validated transition method, never by direct assignment.
- `RECOVERING` is entered and exited only through legal transitions.

The exact transition table is defined in code and documented in the module docstring. It is covered by tests.

> **Note:** Task-completion evidence is **not** enforced in this module. The future orchestration and verification layers will enforce that a task cannot be marked complete without sufficient task-level evidence.

## 9. Component interfaces

Defined with `typing.Protocol`. All I/O-oriented methods are `async`. There are no dependencies on concrete browser implementations.

| Protocol | Members |
|----------|---------|
| `Environment` | `session_id`, `observe()`, `close()` |
| `ActionExecutor` | `execute(action)` |
| `Verifier` | `verify(action, result, before, after)` |

## 10. Testing requirements

Unit tests live in `tests/unit/` and cover:

- [ ] Valid and invalid task requests
- [ ] Constraint validation
- [ ] Unknown-field rejection
- [ ] Required action targets and values
- [ ] Empty element target rejection
- [ ] Required postconditions
- [ ] Serialization and deserialization (round trip)
- [ ] Observation validation
- [ ] Verification status representation
- [ ] Valid and invalid state transitions
- [ ] Terminal state protection
- [ ] Recovery transitions
- [ ] Cancellation
- [ ] Fake executor interface compatibility
- [ ] Additional boundary cases (empty strings, whitespace, naive datetimes, zero and negative limits, and similar)

## 11. Documentation deliverables

- `README.md`: project overview, current module scope, setup, architectural principles, testing commands.
- ADRs in `docs/adr/`:
  - Browser-first development
  - Modular monorepo architecture
  - Typed component contracts
  - Separation of action execution from outcome verification
  - Three-valued verification status

## 12. Engineering constraints

- Do not overengineer.
- Do not introduce infrastructure that is not currently needed.
- Keep models and interfaces independent of future concrete implementations.
- Use clear naming, small modules and explicit type annotations.
- Do not claim that runtime verification, authorization or computer-use functionality has been implemented.

## 13. Acceptance criteria

All of these must pass before the module is declared complete:

```bash
pytest -v
ruff check .
ruff format --check .
mypy grounded
```

`AGENTS.md` also lists `pytest -q`. Either form is acceptable for the same suite. Resolve all failures first.

## 14. Final report

When finished, report:

1. A summary of implemented files and their responsibilities.
2. The actual test and static-analysis results.
3. Architectural decisions made.
4. Known limitations.
5. Any deviations from this specification.

Do not proceed to Module 1.2 without approval.

## 15. Implementation checklist

- [ ] `pyproject.toml`, `.gitignore`, package skeleton
- [ ] `models/base.py`
- [ ] `models/task.py`
- [ ] `models/observation.py`
- [ ] `models/action.py`
- [ ] `models/verification.py`
- [ ] `models/execution.py`
- [ ] `interfaces/environment.py`, `executor.py`, `verifier.py`
- [ ] Unit tests
- [ ] README
- [ ] Five ADRs
- [ ] `pytest`, `ruff check`, `ruff format --check`, `mypy grounded` all green
- [ ] Final report delivered
