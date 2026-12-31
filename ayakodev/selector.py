"""Deterministic, registry-backed natural language test selection."""

import re
from typing import NamedTuple, Protocol

from .test_registry import TestEntry, TestRegistry


class SelectionResult(NamedTuple):
    test_ids: list[str]
    explanation: str


class TestSelector(Protocol):
    def select(self, user_query: str) -> SelectionResult: ...


_CAPABILITY_CUES: dict[str, tuple[str, ...]] = {
    "gesture": ("手势",),
    "json": (),
    "smoke": ("冒烟",),
    "initialization": ("初始化",),
    "state": ("状态", "快照", "tick"),
    "config": ("配置",),
    "validation": ("校验",),
}
_BASELINE_SMOKE_ALIASES = frozenset({"check", "bad", "normal"})


def _contains(text: str, term: str) -> bool:
    term = term.casefold().strip()
    if not term:
        return False
    if term.isascii():
        return re.search(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])", text) is not None
    return term in text


class RuleBasedTestSelector:
    def __init__(self, registry: TestRegistry) -> None:
        self.registry = registry

    def select(self, user_query: str) -> SelectionResult:
        query = user_query.casefold().strip()
        if not query:
            return SelectionResult([], "empty query; no enabled registry asset matched")

        enabled = [entry for entry in self.registry.entries if entry.enabled]
        if query in _BASELINE_SMOKE_ALIASES:
            baseline = next(
                (
                    entry for entry in enabled
                    if {"gesture", "json", "smoke"} <= set(entry.capabilities)
                ),
                None,
            )
            if baseline is not None:
                return SelectionResult(
                    [baseline.test_id],
                    f"baseline smoke intent {query!r} matched registered capabilities gesture/json/smoke",
                )

        capabilities = {
            capability
            for entry in self.registry.entries
            for capability in entry.capabilities
            if any(
                _contains(query, cue)
                for cue in (capability, *_CAPABILITY_CUES.get(capability, ()))
            )
        }

        matches: list[tuple[int, TestEntry, list[str]]] = []
        for entry in enabled:
            if capabilities and not capabilities <= set(entry.capabilities):
                continue
            keyword_hits = [keyword for keyword in entry.keywords if _contains(query, keyword)]
            title_hit = _contains(query, entry.title)
            if not capabilities and not keyword_hits and not title_hit:
                continue
            score = len(keyword_hits) + (2 if title_hit else 0)
            matches.append((score, entry, keyword_hits))

        if not matches:
            return SelectionResult([], "no enabled registry asset matched query metadata")

        best_score = max(score for score, _, _ in matches)
        selected = [(entry, hits) for score, entry, hits in matches if score == best_score]
        test_ids = [entry.test_id for entry, _ in selected]
        explanation = (
            f"matched capabilities {sorted(capabilities)}; "
            + "; ".join(
                f"{entry.test_id}: keywords={hits}, title={_contains(query, entry.title)}"
                for entry, hits in selected
            )
        )
        return SelectionResult(test_ids, explanation)
