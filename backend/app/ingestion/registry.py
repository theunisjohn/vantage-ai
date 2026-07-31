from __future__ import annotations

from typing import Any, Awaitable, Callable

from .types import PreparedDoc

ConsumerFn = Callable[[list[PreparedDoc], dict[str, Any]], Awaitable[dict[str, Any]]]

PIPELINES: dict[str, ConsumerFn] = {}


def register(name: str, fn: ConsumerFn) -> None:
    PIPELINES[name] = fn


def get(name: str) -> ConsumerFn | None:
    return PIPELINES.get(name)


def names() -> list[str]:
    return list(PIPELINES.keys())
