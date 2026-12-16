"""Roadmaps (CLAUDE.md §8): proposals with a diff, user approval, shared progress, schedule.

The backend generates proposals deterministically; nothing becomes the active roadmap until
the user accepts it. A changed profile never edits an accepted roadmap: it makes an update
available, and the user can open a proposal, inspect the diff and accept or reject it.
Finishing tasks is learning progress only; it never changes the confirmed profile.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domains.career import engine
from app.domains.career.catalog import load
from app.domains.career.service import as_of_month, candidate_for
from app.domains.profile.models import CareerGoal, GoalStatus
from app.domains.roadmap import generator
from app.domains.roadmap.models import (
    Roadmap,
    RoadmapVersion,
    TaskProgress,
    TaskStatus,
    VersionStatus,
)

RESOURCE_LINKS = {
    "learning_hub": {"label": "Learning Hub", "href": "#/learning"},
    "speaking_practice": {"label": "Speaking practice", "href": "#/interview/practice"},
    "interview_studio": {"label": "Interview Studio", "href": "#/interview"},
}


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()


def _goal(db: Session, user_id: uuid.UUID, goal_id: uuid.UUID) -> CareerGoal:
    g = db.get(CareerGoal, goal_id)
    if g is None or g.user_id != user_id:
        raise AppError(404, "not_found", "That goal wasn't found.")
    return g


def _roadmap(db: Session, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> Roadmap:
    r = db.get(Roadmap, roadmap_id)
    if r is None or r.user_id != user_id:
        raise AppError(404, "not_found", "That roadmap wasn't found.")
    return r


def _build(
    db: Session, user_id: uuid.UUID, goal: CareerGoal
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cat = load()
    role = cat.roles.get(goal.role_slug) if goal.role_slug else None
    if role is None:
        raise AppError(
            409,
            "no_catalogue_role",
            "This goal isn't linked to a role we have requirements for. Choose a role from the "
            "list when you set the goal to get a roadmap.",
        )
    result = engine.score(candidate_for(db, user_id), cat, as_of=as_of_month(), role=role)
    tasks = generator.generate(result)
    basis = {
        "role_slug": role.slug,
        "role_title": role.title,
        "catalogue_version": cat.version,
        "catalogue_review_state": cat.review_state,
        "formula_version": result.formula_version,
        "inputs_hash": result.inputs_hash,
        "skills": {
            "required": [
                {"requirement": m.requirement, "status": m.status, "via": m.via}
                for m in result.required
            ],
            "preferred": [
                {"requirement": m.requirement, "status": m.status, "via": m.via}
                for m in result.preferred
            ],
        },
        "assumptions": [
            "Only skills confirmed in your profile count as known.",
            "Hours are planning estimates, not measurements.",
            f"Role requirements come from catalogue {cat.version} ({cat.review_state}).",
        ],
    }
    return basis, tasks


def _versions(db: Session, roadmap_id: uuid.UUID) -> list[RoadmapVersion]:
    return list(
        db.scalars(
            select(RoadmapVersion)
            .where(RoadmapVersion.roadmap_id == roadmap_id)
            .order_by(RoadmapVersion.number)
        )
    )


def _accepted(versions: list[RoadmapVersion], r: Roadmap) -> RoadmapVersion | None:
    return next((v for v in versions if v.number == r.accepted_version), None)


def _pending(versions: list[RoadmapVersion]) -> RoadmapVersion | None:
    return next((v for v in reversed(versions) if v.status == VersionStatus.PROPOSED), None)


def _propose(
    db: Session,
    r: Roadmap,
    basis: dict[str, Any],
    tasks: list[dict[str, Any]],
    prev: RoadmapVersion | None,
) -> RoadmapVersion:
    versions = _versions(db, r.id)
    for v in versions:  # only one open proposal at a time
        if v.status == VersionStatus.PROPOSED:
            v.status = VersionStatus.SUPERSEDED
            v.decided_at = _now()
    v = RoadmapVersion(
        roadmap_id=r.id,
        number=(versions[-1].number + 1) if versions else 1,
        status=VersionStatus.PROPOSED,
        generator_version=generator.VERSION,
        basis=basis,
        tasks=tasks,
        diff=generator.diff(prev.tasks if prev else None, tasks),
        created_at=_now(),
    )
    db.add(v)
    db.flush()
    return v


def create(
    db: Session, user_id: uuid.UUID, goal_id: uuid.UUID, hours_per_week: int
) -> dict[str, Any]:
    goal = _goal(db, user_id, goal_id)
    if goal.status != GoalStatus.ACTIVE:
        raise AppError(409, "goal_inactive", "Roadmaps are for active goals.")
    if db.scalar(select(Roadmap).where(Roadmap.goal_id == goal.id)) is not None:
        raise AppError(409, "exists", "This goal already has a roadmap.")
    basis, tasks = _build(db, user_id, goal)
    r = Roadmap(
        user_id=user_id, goal_id=goal.id, hours_per_week=hours_per_week, schedule_start=_today()
    )
    db.add(r)
    db.flush()
    _propose(db, r, basis, tasks, None)
    db.commit()
    return detail(db, user_id, r.id)


def propose_update(db: Session, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> dict[str, Any]:
    r = _roadmap(db, user_id, roadmap_id)
    goal = _goal(db, user_id, r.goal_id)
    basis, tasks = _build(db, user_id, goal)
    versions = _versions(db, r.id)
    current = _accepted(versions, r)
    if current is not None and [t["key"] for t in current.tasks] == [t["key"] for t in tasks]:
        raise AppError(409, "no_change", "Your roadmap is already up to date with your profile.")
    _propose(db, r, basis, tasks, current)
    db.commit()
    return detail(db, user_id, r.id)


def decide(
    db: Session, user_id: uuid.UUID, roadmap_id: uuid.UUID, number: int, decision: str
) -> dict[str, Any]:
    r = _roadmap(db, user_id, roadmap_id)
    versions = _versions(db, r.id)
    v = next((x for x in versions if x.number == number), None)
    if v is None:
        raise AppError(404, "not_found", "That version wasn't found.")
    if v.status != VersionStatus.PROPOSED:
        raise AppError(409, "already_decided", "That proposal was already decided.")
    v.decided_at = _now()
    if decision == "accept":
        old = _accepted(versions, r)
        if old is not None:
            old.status = VersionStatus.SUPERSEDED
        v.status = VersionStatus.ACCEPTED
        r.accepted_version = v.number
    else:
        v.status = VersionStatus.REJECTED
    db.commit()
    return detail(db, user_id, r.id)


def update_settings(
    db: Session,
    user_id: uuid.UUID,
    roadmap_id: uuid.UUID,
    hours_per_week: int | None,
    reschedule: bool,
) -> dict[str, Any]:
    r = _roadmap(db, user_id, roadmap_id)
    if hours_per_week is not None:
        r.hours_per_week = hours_per_week
    if reschedule:
        r.schedule_start = _today()
    db.commit()
    return detail(db, user_id, r.id)


def delete(db: Session, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> None:
    r = _roadmap(db, user_id, roadmap_id)
    db.delete(r)
    db.commit()


def progress_map(db: Session, user_id: uuid.UUID) -> dict[str, TaskProgress]:
    return {
        p.task_key: p
        for p in db.scalars(select(TaskProgress).where(TaskProgress.user_id == user_id))
    }


def set_progress(
    db: Session, user_id: uuid.UUID, task_key: str, status: str, evidence_note: str | None
) -> dict[str, Any]:
    # Only keys that appear in one of the user's roadmaps can be tracked.
    known = {
        t["key"]
        for v in db.scalars(select(RoadmapVersion).join(Roadmap).where(Roadmap.user_id == user_id))
        for t in v.tasks
    }
    if task_key not in known:
        raise AppError(404, "not_found", "That task isn't in your roadmaps.")
    p = db.scalar(
        select(TaskProgress).where(
            TaskProgress.user_id == user_id, TaskProgress.task_key == task_key
        )
    )
    if p is None:
        p = TaskProgress(user_id=user_id, task_key=task_key, status=status)
        db.add(p)
    p.status = status
    p.evidence_note = (evidence_note or "").strip() or None
    p.completed_at = _now() if status == TaskStatus.DONE else None
    db.commit()
    return {"task_key": task_key, "status": p.status, "evidence_note": p.evidence_note}


def _confirmed_skills(db: Session, user_id: uuid.UUID) -> set[str]:
    cat = load()
    return set(engine.candidate_skills(candidate_for(db, user_id), cat))


def _version_out(v: RoadmapVersion) -> dict[str, Any]:
    return {
        "number": v.number,
        "status": v.status,
        "generator_version": v.generator_version,
        "basis": v.basis,
        "diff": v.diff,
        "task_count": len(v.tasks),
        "hours": sum(t["hours"] for t in v.tasks),
        "tasks": [
            {
                "key": t["key"],
                "title": t["title"],
                "importance": t["importance"],
                "hours": t["hours"],
            }
            for t in v.tasks
        ],
        "created_at": v.created_at.isoformat(),
        "decided_at": v.decided_at.isoformat() if v.decided_at else None,
    }


def detail(db: Session, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> dict[str, Any]:
    r = _roadmap(db, user_id, roadmap_id)
    goal = _goal(db, user_id, r.goal_id)
    versions = _versions(db, r.id)
    current = _accepted(versions, r)
    pending = _pending(versions)
    prog = progress_map(db, user_id)
    status_of = {k: p.status for k, p in prog.items()}
    tasks_out: list[dict[str, Any]] = []
    skills_out: list[dict[str, Any]] = []
    update_available = False
    if current is not None:
        sched = generator.schedule(
            current.tasks,
            status_of,
            start=r.schedule_start,
            hours_per_week=r.hours_per_week,
            today=_today(),
        )
        for t in current.tasks:
            p = prog.get(t["key"])
            tasks_out.append(
                {
                    **t,
                    "resources": [RESOURCE_LINKS[x] for x in t["resources"] if x in RESOURCE_LINKS],
                    "status": p.status if p else TaskStatus.NOT_STARTED,
                    "evidence_note": p.evidence_note if p else None,
                    **sched[t["key"]],
                }
            )
        confirmed = _confirmed_skills(db, user_id)
        cat = load()
        by_skill: dict[str, list[dict[str, Any]]] = {}
        for t in tasks_out:
            by_skill.setdefault(t["skill"], []).append(t)
        for skill, ts in by_skill.items():
            skills_out.append(
                {
                    "skill": skill,
                    "learning_tasks_done": sum(1 for t in ts if t["status"] == TaskStatus.DONE),
                    "learning_tasks_total": len(ts),
                    "in_confirmed_profile": cat.canonical_skill(skill) in confirmed,
                }
            )
        if pending is None:
            try:
                _basis, tasks = _build(db, user_id, goal)
            except AppError:
                tasks = current.tasks
            update_available = [t["key"] for t in tasks] != [t["key"] for t in current.tasks]
    active = [t for t in tasks_out if t["status"] != TaskStatus.SKIPPED]
    return {
        "id": str(r.id),
        "goal": {
            "id": str(goal.id),
            "target_role": goal.target_role,
            "is_primary": goal.is_primary,
        },
        "hours_per_week": r.hours_per_week,
        "schedule_start": r.schedule_start.isoformat(),
        "accepted_version": _version_out(current) if current else None,
        "pending_proposal": _version_out(pending) if pending else None,
        "update_available": update_available,
        "tasks": tasks_out,
        "skills": skills_out,
        "progress": {
            "done": sum(1 for t in active if t["status"] == TaskStatus.DONE),
            "total": len(active),
            "hours_done": sum(t["hours"] for t in active if t["status"] == TaskStatus.DONE),
            "hours_total": sum(t["hours"] for t in active),
        },
        "history": [
            {"number": v.number, "status": v.status, "created_at": v.created_at.isoformat()}
            for v in versions
        ],
        "notes": [
            "Finishing tasks is learning progress. It doesn't prove professional skill and never "
            "changes your profile; add a skill to your profile yourself when you're ready.",
        ],
    }


def overview(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    goals = db.scalars(
        select(CareerGoal)
        .where(CareerGoal.user_id == user_id, CareerGoal.status == GoalStatus.ACTIVE)
        .order_by(CareerGoal.is_primary.desc(), CareerGoal.created_at)
    ).all()
    maps = {r.goal_id: r for r in db.scalars(select(Roadmap).where(Roadmap.user_id == user_id))}
    out = []
    for g in goals:
        r = maps.get(g.id)
        d = detail(db, user_id, r.id) if r else None
        out.append(
            {
                "goal": {
                    "id": str(g.id),
                    "target_role": g.target_role,
                    "is_primary": g.is_primary,
                    "has_catalogue_role": bool(g.role_slug and g.role_slug in load().roles),
                },
                "roadmap": None
                if d is None
                else {
                    "id": d["id"],
                    "accepted": d["accepted_version"] is not None,
                    "pending_proposal": d["pending_proposal"] is not None,
                    "update_available": d["update_available"],
                    "progress": d["progress"],
                    "overdue": sum(1 for t in d["tasks"] if t["overdue"]),
                },
            }
        )
    return out
