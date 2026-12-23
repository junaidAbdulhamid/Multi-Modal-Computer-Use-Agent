"""Wait for ownership changes to settle before propagating caller cancellation."""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any


async def settle[T](
    operation: Coroutine[Any, Any, T],
    *,
    rollback: Callable[[T], Coroutine[Any, Any, None]] | None = None,
) -> T:
    """Shield one ownership change and optionally undo a cancelled acquisition."""
    task = asyncio.create_task(operation)
    cancellation: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as exc:
            cancellation = cancellation or exc
        except Exception:
            break  # Retrieve the exception below, including after caller cancellation.

    try:
        result = task.result()
        if cancellation is not None and rollback is not None:
            await settle(rollback(result))
    except Exception as exc:
        if cancellation is not None:
            raise cancellation from exc
        raise

    if cancellation is not None:
        raise cancellation
    return result
