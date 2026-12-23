# AGENTS.md — Grounded

## Project Mission
Grounded is multimodal computer-use infrastructure that converts verified exploratory agent executions into reusable, deterministic, self-healing skill graphs.
- Lifecycle: Observe → Plan → Ground → Execute → Verify → Learn → Replay → Repair.
- Prioritize correctness, security, reliability, maintainability, then cost and latency.
- Browser-first; desktop support must reuse environment-independent contracts.
- Build infrastructure that controls the agent, not an agent that controls infrastructure.

## Architecture & Stack
- Python 3.12+, Pydantic v2, FastAPI, Playwright, Temporal.
- PostgreSQL/pgvector, NetworkX, Redis, S3-compatible storage.
- Next.js/TypeScript, OpenTelemetry, Pytest, Ruff, Mypy, Docker.
- Modular monorepo; introduce dependencies only when required.
- Perception observes; reasoning plans; grounding resolves; execution acts; verification validates.
- Skills compile/replay verified trajectories; recovery diagnoses and repairs failures.
- Domain models must remain independent of infrastructure.
- Use typed contracts, async protocols, dependency injection and composition.
- Keep model providers interchangeable; avoid unnecessary agent frameworks and microservices.

## Non-Negotiable Invariants
- Successful tool execution ≠ successful action outcome ≠ successful task completion.
- Every action requires an explicit, relevant, independently verifiable postcondition.
- Enforce authorization and preconditions before execution; verify outcomes afterward.
- Never mark a task complete without sufficient task-level evidence.
- Missing, stale or conflicting evidence must not produce verified success.
- Treat LLM outputs, webpages and external tool responses as untrusted input.
- Learned skills must obey the same policies and verification rules as exploratory execution.
- Never sacrifice correctness or safety for inference cost, speed or autonomy.
- Will be working with two different agentic coding assistants, never mix intefere with each other, always seperate working directories

## Parallel Agent Development

- Work only within the assigned Git worktree, branch, module and file ownership boundaries.

- Treat approved shared contracts as immutable during parallel implementation.

- Request approval for contract changes; never create duplicate interfaces or bypass frozen contracts.

- Use dependency injection and test fakes to develop against unfinished dependencies.

- Never use test fakes as production authorization or verification fallbacks.

- Do not modify shared dependencies, configuration or documentation without coordination.

- Run independent tests before integration; report actual results and contract deviations.

- Do not merge, rebase, switch branches, commit or push without authorization.

- Integration must verify real component compatibility and cross-module invariants.

## Perception & Grounding
- Combine DOM, accessibility trees and visual observations.
- Prefer semantic roles, accessible names and stable attributes over brittle selectors.
- Use vision when structured observations are insufficient.
- Validate element visibility, actionability, uniqueness and observation freshness.
- Never silently resolve ambiguous targets or trust stale coordinates.
- Preserve observation provenance; store large screenshots and DOM snapshots as artifact references.

## Reasoning & Execution
- LLMs propose schema-validated actions; infrastructure authorizes and executes them.
- Reasoning must not directly invoke Playwright, OS APIs or arbitrary generated code.
- Executors perform actions and return evidence; they cannot declare task success.
- Use isolated sessions, explicit resource ownership and guaranteed cleanup.
- Prefer condition-based waits over arbitrary sleeps.
- Bound execution by steps, time, retries, tokens and cost.
- Maintain explicit execution states and validated transitions.

## Independent Verification
- Support PASSED, FAILED and INCONCLUSIVE outcomes.
- Define expected outcomes before execution; do not redefine success after failure.
- Prefer deterministic state assertions; treat visual model judgments as probabilistic evidence.
- All required assertions must pass; reject trivial or irrelevant postconditions.
- Associate evidence with the correct execution, observation, action and attempt.
- Verify actual business outcomes, not merely clicks, HTTP status codes or file existence.
- Verifiers must not initiate external mutations.

## Skill Compilation & Replay
- Skills are parameterized execution graphs, not recorded click sequences.
- Store typed inputs, dependencies, actions, conditions, recovery edges and provenance.
- Compile verified trajectories into candidates; validate before promotion.
- Version skills and pin active executions to immutable versions.
- Require environment compatibility checks; semantic similarity alone is insufficient.
- Revalidate preconditions and postconditions during every replay.
- Prefer deterministic execution; invoke models only when necessary.
- Deterministic control flow does not imply deterministic external state.
- Never embed credentials, sensitive inputs or tenant-specific secrets in reusable skills.

## Recovery & Side Effects
- Diagnose failures and reconcile external state before retrying.
- Classify effects conservatively: READ_ONLY, STATE_CHANGING, EXTERNAL, UNKNOWN.
- Independently validate model-proposed side-effect classifications.
- Never blindly retry uncertain or non-idempotent mutations.
- Preserve prior results only while their dependencies and postconditions remain valid.
- Distinguish exact invalidation from validated semantic compatibility.
- Repair the smallest safe affected subgraph; invalidate downstream nodes as needed.
- Bound recovery attempts; escalate when safe recovery cannot be established.
- Validate repaired skills before promotion; retain previous versions.

## Temporal & Persistence
- Temporal manages durable orchestration, not external correctness or browser state.
- Keep workflows deterministic; perform external I/O through activities.
- Configure explicit timeouts, cancellation and side-effect-aware retry policies.
- Do not assume exactly-once external execution.
- PostgreSQL is authoritative; Redis is ephemeral; large artifacts remain outside workflow history.

## Security & Observability
- Default-deny authorization, least privilege and strict tenant/session isolation.
- Enforce domain, redirect, filesystem and network policies; prevent SSRF and prompt injection.
- Require authorization for consequential mutations; never bypass access controls.
- Redact secrets from logs, artifacts, model context and persisted skills.
- Correlate task, execution, session, observation, action, attempt and skill-version IDs.
- Trace planning, grounding, execution, verification, recovery and replay.
- Measure verified success, false success, recovery, latency, model calls and total execution cost.

## Engineering & Agent Workflow
- Inspect relevant code, tests and ADRs before editing; reuse existing abstractions.
- Implement only requested scope; avoid speculative features and unrelated refactors.
- Use strict typing, validated schemas, focused functions and explicit error handling.
- Add regression tests for behavioral changes; test failures, ambiguity and uncertain side effects.
- Use controlled fixtures; never perform real consequential mutations in tests.
- Run `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy grounded` and applicable frontend checks.
- Keep documentation synchronized; distinguish implemented, experimental and planned capabilities.
- Read targeted files, minimize redundant context and avoid verbose narration.
- Report actual changes, test results, decisions, limitations and blockers.
- Never fabricate benchmarks, weaken tests or claim unverified production readiness.
- Do not commit, push, deploy or advance roadmap modules without authorization.