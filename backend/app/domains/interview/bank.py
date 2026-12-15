"""Question bank (versioned, draft) and deterministic interview planning.

The plan is created before the interview starts. Each slot holds a primary question plus
easier/harder alternates so difficulty can adapt within bounds from the previous answer's
evidence (CLAUDE.md §9). Seeded by session id: the same inputs give the same plan.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.domains.career.catalog import load as load_catalogue

DATA = Path(__file__).parent / "data" / "questions_v1.json"
TYPES = ("hr", "technical", "project", "behavioral", "mixed", "custom")
DURATIONS = (5, 10, 15, 30, 45)
MINUTES_PER_QUESTION = 3
MAX_QUESTIONS = 15


@dataclass(frozen=True)
class Question:
    id: str
    type: str
    topic: str
    difficulty: int
    text: str
    key_points: tuple[str, ...]
    skill: str | None = None


@dataclass(frozen=True)
class Bank:
    version: str
    review_state: str
    review_note: str
    questions: dict[str, Question]
    followups: dict[str, str]


@lru_cache(maxsize=1)
def load() -> Bank:
    raw: dict[str, Any] = json.loads(DATA.read_text(encoding="utf-8"))
    qs = {
        q["id"]: Question(
            id=q["id"],
            type=q["type"],
            topic=q["topic"],
            difficulty=int(q["difficulty"]),
            text=q["text"],
            key_points=tuple(q.get("key_points", [])),
            skill=q.get("skill"),
        )
        for q in raw["questions"]
    }
    return Bank(raw["version"], raw["review_state"], raw["review_note"], qs, raw["followups"])


def question_count(duration: int) -> int:
    return max(2, min(MAX_QUESTIONS, duration // MINUTES_PER_QUESTION))


def _slot(
    pool: list[Question], difficulty: int, rng: random.Random, used: set[str]
) -> dict[str, Any] | None:
    """Pick a primary question near the target difficulty plus bounded alternates."""
    free = [q for q in pool if q.id not in used]
    if not free:
        return None
    rng.shuffle(free)
    free.sort(key=lambda q: abs(q.difficulty - difficulty))
    primary = free[0]
    used.add(primary.id)
    easier = next(
        (q for q in free[1:] if q.difficulty < primary.difficulty and q.id not in used), None
    )
    harder = next(
        (q for q in free[1:] if q.difficulty > primary.difficulty and q.id not in used), None
    )
    return {
        "question_id": primary.id,
        "type": primary.type,
        "topic": primary.topic,
        "skill": primary.skill,
        "easier": easier.id if easier else None,
        "harder": harder.id if harder else None,
    }


def plan(
    *,
    seed: str,
    kind: str,
    duration: int,
    difficulty: int,
    role_slug: str | None,
    user_skills: list[str],
    projects: list[str],
    topics: list[str],
) -> dict[str, Any]:
    if kind not in TYPES:
        raise AppError(422, "validation_error", "Unknown interview type.")
    if duration not in DURATIONS:
        raise AppError(422, "validation_error", "Choose 5, 10, 15, 30 or 45 minutes.")
    bank = load()
    cat = load_catalogue()
    rng = random.Random(seed)  # noqa: S311 - reproducible plan order, not security
    n = question_count(duration)
    used: set[str] = set()
    by_type: dict[str, list[Question]] = {}
    for q in bank.questions.values():
        by_type.setdefault(q.type, []).append(q)

    role = cat.roles.get(role_slug) if role_slug else None
    role_skills = (
        [cat.canonical_skill(s) for g in (role.required + role.preferred) for s in g]
        if role
        else []
    )
    mine = [cat.canonical_skill(s) for s in user_skills]
    skill_order = list(dict.fromkeys([*role_skills, *mine]))
    tech = [q for q in by_type.get("technical", []) if q.skill in skill_order]
    # Cover different skills before repeating one (topic coverage).
    tech.sort(key=lambda q: (skill_order.index(q.skill or ""), q.difficulty))

    def technical_slot() -> dict[str, Any] | None:
        covered = {
            bank.questions[s["question_id"]].skill for s in slots if s["type"] == "technical"
        }
        for skill in skill_order:
            if skill not in covered:
                pool = [q for q in tech if q.skill == skill]
                if pool and (s := _slot(pool, difficulty, rng, used)):
                    return s
        return _slot(tech, difficulty, rng, used)

    def project_slot(i: int) -> dict[str, Any] | None:
        if not projects:
            return None
        s = _slot(by_type.get("project", []), difficulty, rng, used)
        if s:
            s["project"] = projects[i % len(projects)]
        return s

    slots: list[dict[str, Any]] = []
    limitations: list[str] = []
    if kind == "custom":
        wanted = {t.strip().lower() for t in topics if t.strip()}
        if not wanted:
            raise AppError(422, "validation_error", "Add at least one topic.")
        pool = [
            q
            for q in bank.questions.values()
            if q.type != "project"
            and (
                q.topic.lower() in wanted
                or (q.skill or "") in {cat.canonical_skill(t) for t in wanted}
            )
        ]
        if not pool:
            raise AppError(
                422,
                "topics_unavailable",
                "We don't have questions for those topics yet. Custom topics beyond our question "
                "bank need an AI provider, which isn't available yet.",
            )
        while len(slots) < n and (s := _slot(pool, difficulty, rng, used)):
            slots.append(s)
    else:
        sequence: list[str]
        if kind == "mixed":
            sequence = ["hr", "behavioral", "technical", "project"] * MAX_QUESTIONS
        else:
            sequence = [kind] * MAX_QUESTIONS
        if kind in ("hr", "mixed"):
            intro = bank.questions["hr-01"]
            used.add(intro.id)
            slots.append(
                {
                    "question_id": intro.id,
                    "type": "hr",
                    "topic": intro.topic,
                    "skill": None,
                    "easier": None,
                    "harder": None,
                }
            )
            sequence = sequence[1:]
        p_i = 0
        for t in sequence:
            if len(slots) >= n:
                break
            if t == "technical":
                s = technical_slot()
            elif t == "project":
                s = project_slot(p_i)
                p_i += 1
            else:
                s = _slot(by_type.get(t, []), difficulty, rng, used)
            if s:
                slots.append(s)
        if kind == "technical" and not slots:
            raise AppError(
                422,
                "no_questions",
                "We don't have technical questions for this role or your skills yet. Try HR, "
                "behavioural or project questions.",
            )
        if kind == "project" and not slots:
            raise AppError(
                422,
                "no_projects",
                "Add a project to your profile first. Project questions are about your own work.",
            )
        if kind == "mixed" and not projects:
            limitations.append("No projects in your profile, so project questions were left out.")
        if kind in ("technical", "mixed") and not tech:
            limitations.append("No technical questions match this role yet.")
    if len(slots) < n:
        limitations.append(
            f"Only {len(slots)} suitable questions were available for {duration} minutes."
        )
    return {
        "bank_version": bank.version,
        "slots": slots,
        "limitations": limitations,
    }


def render(question: Question, slot: dict[str, Any]) -> str:
    text = question.text
    if "{project}" in text:
        text = text.replace("{project}", str(slot.get("project") or "your project"))
    return text
