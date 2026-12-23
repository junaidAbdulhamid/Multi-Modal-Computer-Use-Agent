"""Verifier protocol.

Verifiers judge outcomes from independent evidence and must not initiate
external mutations.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from grounded.models.action import AgentAction
from grounded.models.execution import ActionResult
from grounded.models.observation import Observation
from grounded.models.verification import VerificationResult


@runtime_checkable
class Verifier(Protocol):
    async def verify(
        self,
        action: AgentAction,
        result: ActionResult,
        before: Observation,
        after: Observation,
    ) -> VerificationResult: ...
