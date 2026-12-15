"""Versioned role catalogue and skill vocabulary (CLAUDE.md §7).

The catalogue is reference data shipped with the code and versioned by file. Its review
state is shown to users; a draft catalogue must not be presented as authoritative.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data" / "roles_v1.json"


@dataclass(frozen=True)
class Role:
    slug: str
    title: str
    aliases: tuple[str, ...]
    related: tuple[str, ...]
    responsibilities: tuple[str, ...]
    # Each requirement is a group of alternatives: any one satisfies it.
    required: tuple[tuple[str, ...], ...]
    preferred: tuple[tuple[str, ...], ...]
    fields_of_study: tuple[str, ...]
    weights: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Catalogue:
    version: str
    review_state: str
    review_note: str
    default_weights: dict[str, int]
    roles: dict[str, Role]
    canonical: dict[str, str]  # any spelling → canonical skill
    related: frozenset[frozenset[str]]

    def canonical_skill(self, name: str) -> str:
        key = _norm(name)
        return self.canonical.get(key, key)

    def relation(self, have: str, need: str) -> str:
        """'equivalent', 'related' or 'none' between two (already canonical) skills."""
        if have == need:
            return "equivalent"
        if frozenset((have, need)) in self.related:
            return "related"
        return "none"

    def weights_for(self, role: Role) -> dict[str, int]:
        return {**self.default_weights, **role.weights}


def _norm(text: str) -> str:
    return " ".join(text.lower().replace("_", " ").split())


@lru_cache(maxsize=1)
def load() -> Catalogue:
    raw: dict[str, Any] = json.loads(DATA.read_text(encoding="utf-8"))
    canonical: dict[str, str] = {}
    for skill, synonyms in raw["skills"]["equivalents"].items():
        canonical[_norm(skill)] = _norm(skill)
        for s in synonyms:
            canonical.setdefault(_norm(s), _norm(skill))
    related = frozenset(frozenset(_norm(x) for x in pair) for pair in raw["skills"]["related"])
    roles = {}
    for r in raw["roles"]:
        roles[r["slug"]] = Role(
            slug=r["slug"],
            title=r["title"],
            aliases=tuple(_norm(a) for a in r.get("aliases", [])),
            related=tuple(r.get("related", [])),
            responsibilities=tuple(r.get("responsibilities", [])),
            required=tuple(tuple(_norm(s) for s in g) for g in r["required"]),
            preferred=tuple(tuple(_norm(s) for s in g) for g in r.get("preferred", [])),
            fields_of_study=tuple(_norm(f) for f in r.get("fields_of_study", [])),
            weights=dict(r.get("weights", {})),
        )
    weights = dict(raw["default_weights"])
    if sum(weights.values()) != 100:
        raise ValueError("default weights must sum to 100")
    return Catalogue(
        version=raw["version"],
        review_state=raw["review_state"],
        review_note=raw["review_note"],
        default_weights=weights,
        roles=roles,
        canonical=canonical,
        related=related,
    )


_SENIORITY = re.compile(
    r"\b(junior|jr|senior|sr|lead|principal|associate|trainee|intern|fresher|entry level|"
    r"graduate|i{1,3}|[1-3])\b"
)


def _strip_title(title: str) -> str:
    t = _norm(re.sub(r"[()\[\],/|-]", " ", title))
    return " ".join(_SENIORITY.sub(" ", t).split())


def match_role(title: str) -> Role | None:
    """Normalise a free-text role title to a catalogue role. Unknown → None (kept as typed)."""
    cat = load()
    t = _strip_title(title)
    if not t:
        return None
    for role in cat.roles.values():
        names = {_strip_title(role.title), *(_strip_title(a) for a in role.aliases)}
        if t in names:
            return role
    # Containment fallback: the longest catalogue name contained in the title wins.
    best: tuple[int, Role] | None = None
    for role in cat.roles.values():
        for name in {_strip_title(role.title), *(_strip_title(a) for a in role.aliases)}:
            if (
                len(name) >= 4
                and re.search(rf"\b{re.escape(name)}\b", t)
                and (best is None or len(name) > best[0])
            ):
                best = (len(name), role)
    return best[1] if best else None
