# ADR 0004: Separate action execution from outcome verification

**Status:** Accepted

## Context
A successful tool call is not a successful action outcome, and neither is a successful task. Conflating them produces false successes.

## Decision
- `ActionResult` records only what the executor did (`SUCCEEDED`, `FAILED`, `TIMED_OUT`) plus evidence references. Executors cannot declare outcome or task success.
- `VerificationResult` is a separate type produced by a `Verifier` from independent evidence (`before`/`after` observations).
- Every action requires an explicit postcondition, defined before execution.
- The execution state machine allows `COMPLETED` only from `VERIFYING`. Requiring sufficient task-level evidence for completion is left to future orchestration and verification layers.

## Consequences
- Success of an interaction is never evidence of task completion.
- The assertion engine is not implemented in Module 1.1; only its contracts exist.
