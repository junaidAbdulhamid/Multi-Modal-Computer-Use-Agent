"""Controlled browser action execution."""

from grounded.execution.actions import PlaywrightTargetResolver
from grounded.execution.executor import BrowserActionExecutor

__all__ = ["BrowserActionExecutor", "PlaywrightTargetResolver"]
