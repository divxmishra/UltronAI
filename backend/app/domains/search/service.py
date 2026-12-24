"""Global and contextual search (CLAUDE.md §3).

Every query is filtered by the signed-in user's id, so results can only contain the user's
own records plus the public role catalogue. Matching is a case-insensitive substring match
with the user's text escaped, so `%` and `_` are literal. Results are bounded per kind and
in total. Only titles and short labels are returned, never document text.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domains.career import catalog
from app.domains.interview.models import InterviewSession
from app.domains.learning.models import LearningDocument
from app.domains.profile.models import (
    CareerGoal,
    Certification,
    Education,
    Experience,
    Project,
    Skill,
)
from app.domains.resume.models import Resume
from app.domains.roadmap.models import Roadmap, RoadmapVersion

MIN_QUERY = 2
MAX_QUERY = 80
PER_KIND = 5
MAX_RESULTS = 25

# Which result kinds each contextual scope covers. "all" is the global search.
SCOPES: dict[str, tuple[str, ...]] = {
    "all": (
        "skill",
        "experience",
        "project",
        "certification",
        "education",
        "resume",
        "goal",
        "role",
        "interview",
        "document",
        "task",
    ),
    "career": ("goal", "role", "skill"),
    "interview": ("interview",),
    "learning": ("document",),
    "progress": ("task", "interview"),
    "profile": ("skill", "experience", "project", "certification", "education", "resume"),
}

_REPORT_STATES = {"completed"}
_RESUMABLE_STATES = {"planned", "active", "paused", "interrupted"}


@dataclass(frozen=True)
class Hit:
    kind: str
    title: str
    detail: str
    href: str


def _pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def normalize_query(q: str) -> str:
    return " ".join(q.split())[:MAX_QUERY]


def search(db: Session, user_id: uuid.UUID, q: str, scope: str = "all") -> dict[str, Any]:
    query = normalize_query(q)
    kinds = SCOPES[scope]
    if len(query) < MIN_QUERY:
        return {"query": query, "scope": scope, "results": [], "truncated": False}
    like = _pattern(query)
    needle = query.casefold()
    hits: list[Hit] = []
    truncated = False

    def add(found: list[Hit]) -> None:
        nonlocal truncated
        if len(found) > PER_KIND:
            truncated = True
        hits.extend(found[:PER_KIND])

    def rows(model: Any, *columns: Any) -> list[Any]:
        stmt = (
            select(model)
            .where(model.user_id == user_id)
            .where(or_(*(c.ilike(like, escape="\\") for c in columns)))
            .order_by(model.updated_at.desc())
            .limit(PER_KIND + 1)
        )
        return list(db.scalars(stmt))

    if "skill" in kinds:
        add(
            [Hit("skill", s.name, s.level or "Skill", "#/profile") for s in rows(Skill, Skill.name)]
        )
    if "experience" in kinds:
        add(
            [
                Hit("experience", e.title, e.organization or "Experience", "#/profile")
                for e in rows(Experience, Experience.title, Experience.organization)
            ]
        )
    if "project" in kinds:
        add(
            [
                Hit("project", p.name, p.role or "Project", "#/profile")
                for p in rows(Project, Project.name, Project.role)
            ]
        )
    if "certification" in kinds:
        add(
            [
                Hit("certification", c.name, c.issuer or "Certification", "#/profile")
                for c in rows(Certification, Certification.name, Certification.issuer)
            ]
        )
    if "education" in kinds:
        add(
            [
                Hit("education", e.qualification, e.institution or "Education", "#/profile")
                for e in rows(
                    Education,
                    Education.qualification,
                    Education.institution,
                    Education.field_of_study,
                )
            ]
        )
    if "resume" in kinds:
        add(
            [
                Hit("resume", r.title, "Resume", "#/profile/resume")
                for r in rows(Resume, Resume.title)
            ]
        )
    if "goal" in kinds:
        add(
            [
                Hit(
                    "goal",
                    g.target_role,
                    "Primary goal" if g.is_primary else "Career goal",
                    "#/career",
                )
                for g in rows(CareerGoal, CareerGoal.target_role)
            ]
        )
    if "role" in kinds:
        roles = [
            r
            for r in catalog.load().roles.values()
            if needle in r.title.casefold() or any(needle in a for a in r.aliases)
        ]
        add([Hit("role", r.title, "Role catalogue", "#/career") for r in roles[: PER_KIND + 1]])
    if "interview" in kinds:
        found = []
        for s in rows(InterviewSession, InterviewSession.role_title, InterviewSession.kind):
            if s.state in _REPORT_STATES:
                href = f"#/interview/report?id={s.id}"
            elif s.state in _RESUMABLE_STATES:
                href = f"#/interview/session?id={s.id}"
            else:
                href = "#/interview"
            found.append(
                Hit("interview", s.role_title, f"{s.kind.title()} interview · {s.state}", href)
            )
        add(found)
    if "document" in kinds:
        add(
            [
                Hit("document", d.title, d.filename, "#/learning")
                for d in rows(LearningDocument, LearningDocument.title, LearningDocument.filename)
            ]
        )
    if "task" in kinds:
        add(_tasks(db, user_id, needle))

    return {
        "query": query,
        "scope": scope,
        "results": [asdict(h) for h in hits[:MAX_RESULTS]],
        "truncated": truncated or len(hits) > MAX_RESULTS,
    }


def _tasks(db: Session, user_id: uuid.UUID, needle: str) -> list[Hit]:
    """Tasks of the user's accepted roadmap versions (small JSON lists, filtered in Python)."""
    stmt = (
        select(RoadmapVersion.tasks)
        .join(Roadmap, Roadmap.id == RoadmapVersion.roadmap_id)
        .where(Roadmap.user_id == user_id)
        .where(Roadmap.accepted_version == RoadmapVersion.number)
    )
    found: list[Hit] = []
    for tasks in db.scalars(stmt):
        for t in tasks or []:
            title = str(t.get("title", ""))
            if needle in title.casefold():
                found.append(Hit("task", title, "Roadmap task", "#/career/roadmap"))
                if len(found) > PER_KIND:
                    return found
    return found
