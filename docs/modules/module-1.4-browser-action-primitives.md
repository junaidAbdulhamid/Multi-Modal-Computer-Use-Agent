# Module 1.4 Browser Action Primitives

`BrowserActionExecutor` implements both executor protocols from the [Sprint 1 manifest](../contracts/sprint-1-manifest.md). Construct it with a trusted `ExecutionScope`, a `SessionProvider`, a `TargetResolver` and an `ArtifactSink`. The public imports live under `grounded.actions`. The implementation lives under `grounded.execution`.

- Each attempt retrieves its authorized session afresh and runs on the session's initial page. The explicit resolver supports selectors, roles with exact accessible names, and exact text. It checks uniqueness and receives the action's observation ID.
- The frozen action models validate action-specific inputs. Known missing, ambiguous, hidden and disabled targets are refused where applicable. Playwright performs its normal actionability checks at dispatch.
- Navigation waits for the load event. Typing replaces field contents. Select uses option values. Scroll applies a CSS pixel delta to the target or viewport. Keyboard press uses the target or the current focus. Wait observes the specified condition. Download clicks once, saves to a private temporary directory, stores the file through the supplied sink, and removes the temporary source.
- `ActionResult` records the action ID, execution ID, attempt, timing, mechanical status and available evidence. Only refusals before dispatch carry a category. Timeouts and failures during dispatch may have effects. The caller must reconcile external state before retrying. The executor leaves postconditions and download contents for independent verification.
- Timeout-aware Playwright operations inherit the session's configured default. Waits use their contract timeout. Other attempts also have a five-minute executor deadline, which bounds operations whose Playwright API has no timeout parameter.

For uniform enforcement of the configured session timeout, Module 1.3 would need to expose a read-only `BrowserSession.operation_timeout_ms: int`, populated from `BrowserSessionConfig`. That would let the executor derive a deadline for raw keyboard dispatch, viewport evaluation and download saving from public session data.

The production session provider and artifact sink are supplied by callers. Tests use the shared fake provider and sink. Domain and redirect policy, semantic grounding, and post-action observations are outside this module.
