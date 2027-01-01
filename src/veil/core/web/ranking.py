# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes one list out of the answers of several engines: what several of them found, and found early, comes first."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from veil.core.web.asking import PICTURES, Hit
from veil.core.web.links import same_page, site_name

HIDE, LOWER, RAISE = -1, 0, 1
RULES = (HIDE, LOWER, RAISE)
_STEADY = 60  # The usual number of Reciprocal Rank Fusion: the first places count more, but not by far.
_LOWERED, _RAISED = 0.35, 2.5
_CROWDED = 0.6  # For every result of a website after its second one.


@dataclass
class Result:
    hit: Hit
    engines: list[str] = field(default_factory=list)
    score: float = 0
    rule: int | None = None


def rule_of(url: str, rules: Mapping[str, int]) -> int | None:
    """A rule for a website counts for all names below it. The nearest one decides."""
    site = site_name(url)
    while site:
        if site in rules:
            return rules[site]
        site = site.partition(".")[2]
    return None


def merge(answers: Sequence[tuple[str, float, Sequence[Hit]]], rules: Mapping[str, int], kind: str, most: int) -> list[Result]:  # fmt: skip
    """``answers`` holds for each engine its name, its weight and what it found."""
    found: dict[str, Result] = {}
    for engine, weight, hits in answers:
        known: set[str] = set()
        for rank, hit in enumerate(hits):
            key = hit.picture or same_page(hit.url) if kind == PICTURES else same_page(hit.url)
            if key in known:
                continue
            known.add(key)
            if (rule := rule_of(hit.url, rules)) == HIDE:
                continue
            result = found.setdefault(key, Result(hit, rule=rule))
            result.engines.append(engine)
            result.score += weight / (_STEADY + rank) * ({RAISE: _RAISED, LOWER: _LOWERED}.get(rule, 1.0) if rule is not None else 1.0)  # fmt: skip
            result.hit = _richer(result.hit, hit)
    ordered = sorted(found.values(), key=lambda result: -result.score)
    if kind != PICTURES:
        crowd: Counter[str] = Counter()
        for result in ordered:
            site = site_name(result.hit.url)
            crowd[site] += 1
            if result.rule != RAISE:
                result.score *= _CROWDED ** max(0, crowd[site] - 2)
        ordered.sort(key=lambda result: -result.score)
    return ordered[:most]


def _richer(first: Hit, second: Hit) -> Hit:
    """Keep what the first engine said, and complete it with what only the second one knows."""
    missing = {name: value for name in ("text", "preview", "picture", "width", "height", "moment", "length") if not getattr(first, name) and (value := getattr(second, name))}  # fmt: skip
    return replace(first, **missing)
