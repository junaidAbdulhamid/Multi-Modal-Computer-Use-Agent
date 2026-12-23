# ADR 0005: Three-valued verification status

**Status:** Accepted

## Context
Verification evidence can be missing, stale, conflicting or probabilistic (for example visual judgments). A boolean forces ambiguity into either success or failure.

## Decision
Use `VerificationStatus` with `PASSED`, `FAILED` and `INCONCLUSIVE`. `VerificationResult` validates its aggregate status against its required assertion results (optional ones are recorded but do not count):

- any `FAILED` assertion makes the result `FAILED`;
- `PASSED` requires at least one assertion and all assertions `PASSED`;
- everything else, including no assertions, is `INCONCLUSIVE`.

## Consequences
- A passed assertion must cite an observation or evidence. Artifact contents are not inspected.
- `is_verified` additionally binds the result to the execution attempt and a post-action observation.
- Callers must handle `INCONCLUSIVE` explicitly (for example by re-observing or escalating); it must not be treated as success.
