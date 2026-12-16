"""Deterministic roadmap generation and scheduling (`roadmap-v1`, CLAUDE.md §8).

Input: the deterministic match result for the goal's catalogue role (confirmed profile facts
only). Output: an ordered task list. Same inputs and version → same tasks.

* Missing required skill → learn the basics, practise, build a small project.
* Transferable (a related skill is confirmed) → one bridging task, then a small project.
* Missing preferred skill → learn the basics, practise.
* Matched skills get no tasks.

Resources point only to ULTRON features (Learning Hub, Speaking practice, Interview Studio).
No external links are generated: CLAUDE.md §8 forbids fabricated links, and no curated list
has been reviewed yet. Durations are planning estimates, shown as such.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.domains.career.engine import MatchResult, SkillMatch

VERSION = "roadmap-v1"


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    objective: str
    instructions: str
    mode: str
    hours: int
    difficulty: str
    deliverable: str
    assessment: str
    resources: tuple[str, ...]


BASICS = Template(
    "basics",
    "Learn the core ideas of {skill}",
    "Understand what {skill} is for and its main concepts.",
    "Study one beginner source. Upload your notes or a guide to the Learning Hub so you can "
    "search them later.",
    "reading",
    4,
    "beginner",
    "One page of notes in your own words.",
    "Explain {skill} aloud in Speaking practice (Technical explanations).",
    ("learning_hub", "speaking_practice"),
)
PRACTICE = Template(
    "practice",
    "Practise {skill} with small exercises",
    "Use {skill} on small, self-contained problems.",
    "Do five short exercises. Keep each solution with a note on what you learned.",
    "guided_exercises",
    5,
    "beginner",
    "Five solved exercises saved in your notes or a repository.",
    "Self-check against your notes, then try a technical interview that covers it.",
    ("interview_studio",),
)
PROJECT = Template(
    "project",
    "Build a small project that uses {skill}",
    "Show {skill} in a working piece of work you can talk about.",
    "Pick a small problem you care about. Keep the scope to a weekend. Write a short README.",
    "project",
    8,
    "intermediate",
    "A working project with a short README.",
    "Explain it in Speaking practice (Project explanation). Add it to your profile yourself "
    "if you want it counted.",
    ("speaking_practice",),
)
BRIDGE = Template(
    "bridge",
    "Bridge to {skill} from a related skill",
    "Use what you already know ({via}) to learn {skill} faster.",
    "List what carries over and what is different. Redo one small exercise in {skill}.",
    "guided_exercises",
    3,
    "intermediate",
    "A short comparison note and one redone exercise.",
    "Explain the differences aloud in Speaking practice.",
    ("learning_hub", "speaking_practice"),
)


def skill_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "skill"


def _task(t: Template, group: list[str], importance: str, via: str | None) -> dict[str, Any]:
    skill = group[0]
    fmt = {"skill": skill, "via": via or ""}
    return {
        "key": f"{skill_key(skill)}:{t.key}",
        "skill": skill,
        "alternatives": group[1:],
        "importance": importance,
        "title": t.title.format(**fmt),
        "objective": t.objective.format(**fmt),
        "instructions": t.instructions.format(**fmt),
        "mode": t.mode,
        "hours": t.hours,
        "difficulty": t.difficulty,
        "deliverable": t.deliverable.format(**fmt),
        "assessment": t.assessment.format(**fmt),
        "resources": list(t.resources),
        "prerequisites": [],
    }


def _with_prereqs(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Within one skill, each task depends on the previous one."""
    last: dict[str, str] = {}
    for t in tasks:
        prev = last.get(t["skill"])
        t["prerequisites"] = [prev] if prev else []
        last[t["skill"]] = t["key"]
    return tasks


def _via_skill(m: SkillMatch) -> str:
    # e.g. "skill: Java (related)", "used in Intern (related)" → "skill: Java"
    return (m.via or "a related skill").removesuffix(" (related)")


def generate(result: MatchResult) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for m in result.required:
        if m.status == "missing":
            tasks += [
                _task(t, m.requirement, "required", None) for t in (BASICS, PRACTICE, PROJECT)
            ]
        elif m.status == "transferable":
            via = _via_skill(m)
            tasks += [_task(t, m.requirement, "required", via) for t in (BRIDGE, PROJECT)]
    for m in result.preferred:
        if m.status == "missing":
            tasks += [_task(t, m.requirement, "preferred", None) for t in (BASICS, PRACTICE)]
        elif m.status == "transferable":
            tasks.append(_task(BRIDGE, m.requirement, "preferred", _via_skill(m)))
    return _with_prereqs(tasks)


def diff(old: list[dict[str, Any]] | None, new: list[dict[str, Any]]) -> dict[str, Any]:
    before = {t["key"]: t for t in old or []}
    after = {t["key"]: t for t in new}
    return {
        "added": [{"key": k, "title": after[k]["title"]} for k in after if k not in before],
        "removed": [{"key": k, "title": before[k]["title"]} for k in before if k not in after],
        "unchanged": sum(1 for k in after if k in before),
    }


def schedule(
    tasks: list[dict[str, Any]],
    progress: dict[str, str],
    *,
    start: date,
    hours_per_week: int,
    today: date,
) -> dict[str, dict[str, Any]]:
    """Due dates for unfinished tasks, in order, spending `hours_per_week` from `start`.

    Done or skipped tasks take no time. Returns key → {due, overdue}.
    """
    per_day = max(hours_per_week, 1) / 7
    used = 0.0
    out: dict[str, dict[str, Any]] = {}
    for t in tasks:
        status = progress.get(t["key"], "not_started")
        if status in ("done", "skipped"):
            out[t["key"]] = {"due": None, "overdue": False}
            continue
        used += t["hours"]
        due = start + timedelta(days=max(1, round(used / per_day)))
        out[t["key"]] = {"due": due.isoformat(), "overdue": due < today}
    return out
