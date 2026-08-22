"""
Week 1 — Type hints. Six exercises.

Run:   backend/.venv/bin/python practice/week01_typing/exercises.py
Goal:  make every check print PASS. Read the FAIL message, fix, re-run.

Only edit code between the "YOUR CODE" markers.
"""

from __future__ import annotations

import inspect
import typing
from typing import Any, Awaitable, Callable, Literal, Protocol


# =============================================================================
# EX 1 — Annotate a function
#
# Real reference: backend/app/llm/base.py :: is_reasoning_model
# Below is the same idea with the annotations stripped off.
# Add them: it takes a string, it returns a bool.
# =============================================================================

# --- YOUR CODE (ex1) ---
def looks_like_reasoning_model(model):
    return "gpt-5" in (model or "").lower()
# --- END ---


# =============================================================================
# EX 2 — A Literal type alias
#
# Real reference: backend/app/ingestion/types.py
#     PipelineName = Literal["rag", "graph", "tabular"]
#
# The chunker registry (backend/app/rag/splitters/) has exactly five splitters:
# character, recursive, semantic, sentence, token.
# Define SplitterName as a Literal alias over those five names.
# =============================================================================

# --- YOUR CODE (ex2) ---
SplitterName = None
# --- END ---


# =============================================================================
# EX 3 — A Callable type alias, and something that satisfies it
#
# Real reference: backend/app/ingestion/registry.py
#     ConsumerFn = Callable[[list[PreparedDoc], dict[str, Any]], Awaitable[dict[str, Any]]]
#
# 3a. Define ValidatorFn: a callable taking (str, dict[str, Any]) and returning
#     list[str]  (a list of error messages, empty when valid).
# 3b. Write a function `validate_chunk_config` that satisfies it: given a name
#     and a config dict, return ["size must be > 0"] when config["size"] <= 0,
#     otherwise an empty list. Annotate it fully.
# =============================================================================

# --- YOUR CODE (ex3) ---
ValidatorFn = None


def validate_chunk_config(name, config):
    return []
# --- END ---


# =============================================================================
# EX 4 — Spot the lying annotations
#
# Each function below has an annotation that does NOT match what it does.
# Fix the ANNOTATIONS (not the bodies) so they tell the truth.
# =============================================================================

# --- YOUR CODE (ex4) ---
def splitter_names() -> str:
    return ["character", "recursive", "semantic", "sentence", "token"]


def find_overlap(config: dict[str, Any]) -> int:
    # returns None when the key is missing — the annotation must admit that
    return config.get("overlap")


def chunk_count(pieces: list) -> str:
    return len(pieces)
# --- END ---


# =============================================================================
# EX 5 — Optional parameters
#
# Real reference: backend/app/rag/splitters/character.py :: CharacterSplitter.split
#     async def split(self, segments, *, config, embed_client=None, tokenizer=None)
#
# Annotate `build_meta` so that:
#   - page_number may be an int or absent (None)
#   - section_title may be a str or absent (None)
#   - extra is a dict of str -> Any that may be omitted, and its default is
#     declared SAFELY (do NOT write `extra: dict = {}` — 5e checks you didn't;
#     since it can be omitted, its annotation must admit None too)
#   - it returns dict[str, Any]
# =============================================================================

# --- YOUR CODE (ex5) ---
def build_meta(page_number, section_title, extra):
    meta = {"page_number": page_number, "section_title": section_title}
    meta.update(extra or {})
    return meta
# --- END ---


# =============================================================================
# EX 6 — Structural typing with Protocol
#
# Real reference: backend/app/llm/base.py :: EmbeddingClient
#     class EmbeddingClient(Protocol):
#         async def embed(self, texts: list[str]) -> list[list[float]]: ...
#         @property
#         def dimensions(self) -> int: ...
#
# FakeEmbedder below is MEANT to satisfy EmbeddingClientLike but doesn't.
# Fix FakeEmbedder so it structurally matches the protocol.
# (Note: no inheritance involved. That is the whole point of Protocol.)
# =============================================================================


class EmbeddingClientLike(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    @property
    def dimensions(self) -> int: ...


# --- YOUR CODE (ex6) ---
class FakeEmbedder:
    def embed_texts(self, texts):
        return [[0.0] * 3 for _ in texts]

    def dimensions(self):
        return 3
# --- END ---


# =============================================================================
# CHECKS — do not edit below this line
# =============================================================================

_results: list[tuple[str, bool, str]] = []


def check(label: str, ok: bool, hint: str = "") -> None:
    _results.append((label, ok, hint))


def hints_of(fn: Callable[..., Any]) -> dict[str, Any]:
    try:
        return typing.get_type_hints(fn)
    except Exception as exc:  # unresolvable annotation
        return {"__error__": exc}


def run() -> None:
    # ---- ex1
    h = hints_of(looks_like_reasoning_model)
    check("1a param annotated as str", h.get("model") is str,
          f"got {h.get('model')!r} for `model`, expected str")
    check("1b returns bool", h.get("return") is bool,
          f"got {h.get('return')!r} as return type, expected bool")

    # ---- ex2
    ok2 = typing.get_origin(SplitterName) is Literal
    args2 = set(typing.get_args(SplitterName)) if ok2 else set()
    check("2a SplitterName is a Literal", ok2,
          "use Literal[...] — see PipelineName in app/ingestion/types.py")
    check("2b covers the five splitters",
          args2 == {"character", "recursive", "semantic", "sentence", "token"},
          f"got {sorted(args2)}")

    # ---- ex3
    ok3 = typing.get_origin(ValidatorFn) in (collections_abc_callable(), Callable)
    check("3a ValidatorFn is a Callable alias", ok3,
          "use Callable[[...], ...] — see ConsumerFn in app/ingestion/registry.py")
    if ok3:
        params, ret = typing.get_args(ValidatorFn)[0], typing.get_args(ValidatorFn)[1]
        check("3b ValidatorFn params are (str, dict[str, Any])",
              list(params) == [str, dict[str, Any]], f"got {params}")
        check("3c ValidatorFn returns list[str]", ret == list[str], f"got {ret}")
    else:
        check("3b ValidatorFn params are (str, dict[str, Any])", False, "fix 3a first")
        check("3c ValidatorFn returns list[str]", False, "fix 3a first")

    h = hints_of(validate_chunk_config)
    check("3d validate_chunk_config fully annotated",
          h.get("name") is str and h.get("config") == dict[str, Any]
          and h.get("return") == list[str],
          f"got {h}")
    check("3e validate_chunk_config behaves",
          validate_chunk_config("character", {"size": 0}) == ["size must be > 0"]
          and validate_chunk_config("character", {"size": 800}) == [],
          "check the body's logic")

    # ---- ex4
    check("4a splitter_names -> list[str]",
          hints_of(splitter_names).get("return") == list[str],
          f"got {hints_of(splitter_names).get('return')}")
    check("4b find_overlap -> int | None",
          hints_of(find_overlap).get("return") == typing.Optional[int],
          f"got {hints_of(find_overlap).get('return')}; use `int | None`")
    h = hints_of(chunk_count)
    check("4c chunk_count -> int", h.get("return") is int, f"got {h.get('return')}")
    check("4d chunk_count param is a parameterised list",
          typing.get_origin(h.get("pieces")) is list,
          "bare `list` says nothing — say what is inside it, e.g. list[str]")

    # ---- ex5
    h = hints_of(build_meta)
    check("5a page_number: int | None", h.get("page_number") == typing.Optional[int],
          f"got {h.get('page_number')}")
    check("5b section_title: str | None", h.get("section_title") == typing.Optional[str],
          f"got {h.get('section_title')}")
    check("5c extra: dict[str, Any] | None",
          h.get("extra") == typing.Optional[dict[str, Any]],
          f"got {h.get('extra')}; it must admit None because of 5e")
    check("5d returns dict[str, Any]", h.get("return") == dict[str, Any],
          f"got {h.get('return')}")
    default = inspect.signature(build_meta).parameters["extra"].default
    check("5e extra has a safe default (not a shared mutable {})",
          default is None,
          f"default is {default!r} — a literal {{}} is created ONCE and shared "
          "across every call; use None and coalesce in the body")

    # ---- ex6
    e = FakeEmbedder()
    check("6a has .embed(texts)", callable(getattr(e, "embed", None)),
          "the protocol names the method `embed`, not `embed_texts`")
    check("6b .dimensions is a property returning int",
          isinstance(getattr(type(e), "dimensions", None), property)
          and e.dimensions == 3,
          "the protocol declares `dimensions` as a @property, so it is an "
          "attribute (e.dimensions), not a call (e.dimensions())")
    check("6c embed returns list[list[float]] shaped output",
          callable(getattr(e, "embed", None))
          and e.embed(["a", "b"]) == [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
          "fix 6a first")

    passed = sum(1 for _, ok, _ in _results if ok)
    for label, ok, hint in _results:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {label}"
        if not ok and hint:
            line += f"\n         -> {hint}"
        print(line)
    print(f"\n{passed}/{len(_results)} checks passing")
    if passed == len(_results):
        print("Week 1 exercises complete. Tell Claude you're done.")


def collections_abc_callable():
    import collections.abc

    return collections.abc.Callable


if __name__ == "__main__":
    run()
