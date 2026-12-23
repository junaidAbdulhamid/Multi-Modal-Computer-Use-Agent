# Grounded

Grounded is multimodal computer-use infrastructure. It is designed to combine DOM, accessibility-tree and visual observations with **independent post-condition verification**. Its long-term goal is to convert verified exploratory agent runs into reusable, parameterized skill graphs that replay with minimal model inference and can be repaired when interfaces change.

> **Status: early foundation.** Only Module 1.1 exists. There is no browser automation, LLM integration, runtime verification, authorization or computer-use functionality yet.

## Current scope: Module 1.1

Implemented:

- Validated Pydantic v2 contracts (`grounded/models/`): tasks, observations, actions, postconditions, verification results, action results and execution state.
- A validated execution state machine with enforced legal transitions and protected terminal states.
- `typing.Protocol` interfaces (`grounded/interfaces/`): `Environment`, `ActionExecutor`, `Verifier`.
- Unit tests for all of the above.

Not implemented (planned in later modules): browser automation, perception, grounding, LLM providers, the assertion engine, authorization policies, Temporal, persistence, skill compilation and replay, frontend.

`side_effect` classifications and `ExecutionConstraints` are **declarations only**. Nothing enforces them yet. Task-completion evidence will be enforced by future orchestration and verification layers; the state machine alone does not prove a task succeeded.

## Setup

Requires Python 3.12+.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Testing and checks

```bash
pytest -v
ruff check .
ruff format --check .
mypy grounded
```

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
