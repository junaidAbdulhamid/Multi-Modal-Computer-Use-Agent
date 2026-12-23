"""Action executor protocol.

Executors perform actions and return evidence. They cannot declare task success.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from grounded.models.action import AgentAction
from grounded.models.execution import ActionResult


@runtime_checkable
class ActionExecutor(Protocol):
    async def execute(self, action: AgentAction) -> ActionResult: ...
