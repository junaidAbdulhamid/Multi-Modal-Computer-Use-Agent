"""Session ownership, execution scope and observation lineage.

These identifiers are NOT credentials. Knowing them must grant nothing to an
untrusted party. Trusted orchestration code builds an ``ExecutionScope`` from its
own authenticated context, never from model output, page content or an action.
Authentication itself is not implemented.
"""

from __future__ import annotations

from uuid import UUID

from grounded.models.action import AgentAction
from grounded.models.base import GroundedModel
from grounded.models.observation import Observation


class SessionOwner(GroundedModel):
    """Who a session is allocated to. Fixed for the life of the session."""

    tenant_id: UUID
    task_id: UUID
    execution_id: UUID


class ExecutionScope(GroundedModel):
    """One owner's claim to use one session. All four identifiers must match."""

    owner: SessionOwner
    session_id: UUID


def observation_lineage_errors(
    scope: ExecutionScope, action: AgentAction, observation: Observation
) -> list[str]:
    """Return why ``observation`` cannot be the basis for ``action`` in ``scope``.

    Call before execution. An empty list establishes lineage only, not freshness.
    """
    errors: list[str] = []
    if observation.observation_id != action.observation_id:
        errors.append("action was not planned on this observation")
    if observation.session_id != scope.session_id:
        errors.append("observation belongs to a different session")
    return errors
