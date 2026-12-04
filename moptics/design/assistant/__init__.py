"""Assistenzmodus: Aufgaben des Assistenten „Neues System“ (ohne Qt)."""

from .tasks import (
    TASKS, Input, Task, build, light_sources, normalize, source_name,
    validate,
)

__all__ = ["Input", "TASKS", "Task", "build", "light_sources", "normalize",
           "source_name", "validate"]
