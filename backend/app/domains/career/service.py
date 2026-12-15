"""Career Intelligence: role fit for the user's goals, job matching, feedback, saved jobs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domains.career import engine
from app.domains.career.catalog import Role, load
from app.domains.career.models import (
    Job,
    JobFeedback,
    JobSource,
    JobStatus,
    MatchRecord,
    SavedJob,
    SavedStatus,
    SourceState,
)
from app.domains.profile.models import (
    CareerGoal,
    Education,
    Experience,
    GoalStatus,
    Project,
    ReviewState,
    Skill,
)
from app.domains.profile.service import get_profile

JOB_RECENCY_DAYS = 30


def as_of_month(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now.year:04d}-{now.month:02d}"


def candidate_for(db: Session, user_id: uuid.UUID) -> engine.Candidate:
    """Confirmed facts only. Proposals never influence scores (CLAUDE.md §6/§7)."""
    confirmed = ReviewState.CONFIRMED
    skills = db.scalars(
        select(Skill).where(Skill.user_id == user_id, Skill.review_state == confirmed)
    ).all()
    exps = db.scalars(
        select(Experience).where(
            Experience.user_id == user_id, Experience.review_state == confirmed
        )
    ).all()
    projects = db.scalars(
        select(Project).where(Project.user_id == user_id, Project.review_state == confirmed)
    ).all()
    edu = db.scalars(
        select(Education).where(Education.user_id == user_id, Education.review_state == confirmed)
    ).all()
    p = get_profile(db, user_id)
    return engine.Candidate(
        skills=tuple(sorted((engine.SkillFact(s.name, s.level) for s in skills), key=str)),
        experience=tuple(
            sorted(
                (
                    engine.ExperienceFact(
                        e.kind,
                        e.title,
                        e.start_month,
                        e.end_month,
                        e.is_current,
                        tuple(sorted(e.skills_used or [])),
                    )
                    for e in exps
                ),
                key=str,
            )
        ),
        projects=tuple(
            sorted(
                (
                    engine.ProjectFact(
                        pr.name, tuple(sorted(pr.skills_used or [])), pr.experience_id is not None
                    )
                    for pr in projects
                ),
                key=str,
            )
        ),
        education=tuple(
            sorted(
                (
                    engine.EducationFact(e.level, e.field_of_study, e.status, e.active_backlogs)
                    for e in edu
                ),
                key=str,
            )
        ),
        preferences=engine.Preferences(
            work_modes=tuple(sorted(p.work_modes or [])),
            target_cities=tuple(sorted(p.target_cities or [])),
            open_to_relocation=p.open_to_relocation,
            job_types=tuple(sorted(p.job_types or [])),
        ),
    )


def _record(
    db: Session, user_id: uuid.UUID, kind: str, key: str, result: engine.MatchResult
) -> MatchRecord:
    """Persist only when something changed; earlier scores stay as history."""
    current = db.scalar(
        select(MatchRecord).where(
            MatchRecord.user_id == user_id,
            MatchRecord.target_kind == kind,
            MatchRecord.target_key == key,
            MatchRecord.is_current.is_(True),
        )
    )
    if current is not None and current.inputs_hash == result.inputs_hash:
        return current
    if current is not None:
        current.is_current = False
    rec = MatchRecord(
        user_id=user_id,
        target_kind=kind,
        target_key=key,
        formula_version=result.formula_version,
        catalogue_version=result.catalogue_version,
        inputs_hash=result.inputs_hash,
        score=result.score,
        eligibility=result.eligibility.status if result.eligibility else None,
        details=result.as_dict(),
        is_current=True,
    )
    db.add(rec)
    db.flush()
    return rec


def _history(db: Session, user_id: uuid.UUID, kind: str, key: str) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(MatchRecord)
        .where(
            MatchRecord.user_id == user_id,
            MatchRecord.target_kind == kind,
            MatchRecord.target_key == key,
        )
        .order_by(MatchRecord.created_at.desc())
        .limit(10)
    ).all()
    return [
        {
            "score": r.score,
            "formula_version": r.formula_version,
            "catalogue_version": r.catalogue_version,
            "at": r.created_at,
        }
        for r in rows
    ]


def role_summary(role: Role) -> dict[str, Any]:
    return {
        "slug": role.slug,
        "title": role.title,
        "responsibilities": list(role.responsibilities),
        "related": list(role.related),
    }


def role_fit(db: Session, user_id: uuid.UUID, slug: str) -> dict[str, Any]:
    cat = load()
    role = cat.roles.get(slug)
    if role is None:
        raise AppError(404, "not_found", "That role isn't in the catalogue.")
    result = engine.score(candidate_for(db, user_id), cat, as_of=as_of_month(), role=role)
    _record(db, user_id, "role", slug, result)
    history = _history(db, user_id, "role", slug)
    db.commit()
    return {
        "role": role_summary(role),
        "result": result.as_dict(),
        "history": history,
        "catalogue": {"version": cat.version, "review_state": cat.review_state},
    }


def overview(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    """Role fit for every active goal, plus evidence-based role suggestions."""
    cat = load()
    cand = candidate_for(db, user_id)
    as_of = as_of_month()
    goals = db.scalars(
        select(CareerGoal)
        .where(CareerGoal.user_id == user_id, CareerGoal.status == GoalStatus.ACTIVE)
        .order_by(CareerGoal.is_primary.desc(), CareerGoal.created_at)
    ).all()
    has_evidence = bool(cand.skills or cand.experience or cand.projects)
    goal_items = []
    for g in goals:
        role = cat.roles.get(g.role_slug) if g.role_slug else None
        if role is None:
            goal_items.append(
                {
                    "goal_id": g.id,
                    "target_role": g.target_role,
                    "is_primary": g.is_primary,
                    "role": None,
                    "score": None,
                }
            )
            continue
        res = engine.score(cand, cat, as_of=as_of, role=role)
        _record(db, user_id, "role", role.slug, res)
        goal_items.append(
            {
                "goal_id": g.id,
                "target_role": g.target_role,
                "is_primary": g.is_primary,
                "role": role_summary(role),
                "score": res.score,
                # With no skills, experience or projects a number would mostly reflect
                # "unknown" credits; the UI asks for detail instead of showing it.
                "insufficient_evidence": not has_evidence,
                "missing_required": [m.requirement for m in res.required if m.status == "missing"],
            }
        )
    suggestions = []
    if has_evidence:
        goal_slugs = {g.role_slug for g in goals}
        scored = []
        for role in cat.roles.values():
            if role.slug in goal_slugs:
                continue
            res = engine.score(cand, cat, as_of=as_of, role=role)
            matched = [m for m in res.required if m.status == "matched"]
            if matched:
                scored.append((res.score, role, matched))
        scored.sort(key=lambda t: (-t[0], t[1].slug))
        for s, role, matched in scored[:3]:
            suggestions.append(
                {
                    "role": role_summary(role),
                    "score": s,
                    "why": [m.via for m in matched if m.via],
                }
            )
    db.commit()
    return {
        "goals": goal_items,
        "suggestions": suggestions,
        "catalogue": {
            "version": cat.version,
            "review_state": cat.review_state,
            "review_note": cat.review_note,
        },
        "formula_version": engine.FORMULA_VERSION,
        "weights": cat.default_weights,
        "as_of": as_of,
    }


def catalogue_roles() -> list[dict[str, Any]]:
    return [role_summary(r) for r in sorted(load().roles.values(), key=lambda r: r.title)]


# --- jobs --------------------------------------------------------------------------------


def job_requirements(job: Job) -> engine.JobRequirements:
    r = job.requirements or {}
    return engine.JobRequirements(
        min_experience_months=r.get("min_experience_months"),
        education_levels_any=tuple(r.get("education_levels_any", [])),
        accepts_pursuing=r.get("accepts_pursuing"),
        allows_active_backlogs=r.get("allows_active_backlogs"),
        work_mode=job.work_mode,
        city=job.city,
        job_type=job.job_type,
        required=tuple(tuple(g) for g in r.get("required", [])),
        preferred=tuple(tuple(g) for g in r.get("preferred", [])),
    )


def _hidden(db: Session, user_id: uuid.UUID) -> tuple[set[str], set[str], set[uuid.UUID]]:
    rows = db.scalars(select(JobFeedback).where(JobFeedback.user_id == user_id)).all()
    companies = {r.company_key for r in rows if r.kind == "hide_company" and r.company_key}
    roles = {r.role_slug for r in rows if r.kind == "hide_role" and r.role_slug}
    jobs = {r.job_id for r in rows if r.kind == "not_relevant" and r.job_id}
    return companies, roles, jobs


def job_out(job: Job, result: engine.MatchResult, source: JobSource) -> dict[str, Any]:
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "role_slug": job.role_slug,
        "city": job.city,
        "work_mode": job.work_mode,
        "job_type": job.job_type,
        "salary_text": job.salary_text,
        "compensation": job.compensation,
        "status": job.status,
        "posted_at": job.posted_at,
        "last_verified_at": job.last_verified_at,
        "source": {"name": source.name, "url": job.source_url},
        "score": result.score,
        "eligibility": result.eligibility.status if result.eligibility else None,
        "match": result.as_dict(),
    }


def list_jobs(
    db: Session, user_id: uuid.UUID, *, min_score: int = 0, limit: int = 50
) -> dict[str, Any]:
    approved = db.scalars(select(JobSource).where(JobSource.state == SourceState.APPROVED)).all()
    if not approved:
        return {
            "jobs": [],
            "sources_available": 0,
            "message": "No job source has been verified as permitted yet, so there are no "
            "listings. Role fit above still works from your profile.",
        }
    by_id = {s.id: s for s in approved}
    cutoff = datetime.now(UTC) - timedelta(days=JOB_RECENCY_DAYS)
    jobs = db.scalars(
        select(Job)
        .where(
            Job.source_id.in_(by_id),
            Job.duplicate_of.is_(None),
            Job.status.in_([JobStatus.ACTIVE, JobStatus.UNKNOWN]),
            Job.last_verified_at >= cutoff,
        )
        .order_by(Job.posted_at.desc().nulls_last())
        .limit(500)
    ).all()
    companies, roles, hidden_jobs = _hidden(db, user_id)
    cand = candidate_for(db, user_id)
    cat = load()
    as_of = as_of_month()
    out = []
    for job in jobs:
        if job.company_key in companies or job.role_slug in roles or job.id in hidden_jobs:
            continue
        role = cat.roles.get(job.role_slug) if job.role_slug else None
        res = engine.score(cand, cat, as_of=as_of, role=role, job=job_requirements(job))
        # Eligibility is a strict filter that ranking preferences can't override.
        if res.eligibility and res.eligibility.status == "ineligible":
            continue
        if res.score < min_score:
            continue
        out.append(job_out(job, res, by_id[job.source_id]))
    out.sort(key=lambda j: (-j["score"], str(j["id"])))
    return {"jobs": out[:limit], "sources_available": len(approved), "message": None}


def _job(db: Session, job_id: uuid.UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise AppError(404, "not_found", "That job wasn't found.")
    return job


FEEDBACK_KINDS = {"relevant", "not_relevant", "hide_company", "hide_role"}


def add_feedback(db: Session, user_id: uuid.UUID, job_id: uuid.UUID, kind: str) -> None:
    if kind not in FEEDBACK_KINDS:
        raise AppError(422, "validation_error", "Unknown feedback type.")
    job = _job(db, job_id)
    db.add(
        JobFeedback(
            user_id=user_id,
            kind=kind,
            job_id=job.id,
            company_key=job.company_key if kind == "hide_company" else None,
            role_slug=job.role_slug if kind == "hide_role" else None,
        )
    )
    db.commit()


def save_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID, status: str) -> SavedJob:
    if status not in set(SavedStatus):
        raise AppError(422, "validation_error", "Unknown status.")
    _job(db, job_id)
    saved = db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.job_id == job_id)
    )
    if saved is None:
        saved = SavedJob(user_id=user_id, job_id=job_id, status=status)
        db.add(saved)
    else:
        saved.status = status
    db.commit()
    return saved


def unsave_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> None:
    saved = db.scalar(
        select(SavedJob).where(SavedJob.user_id == user_id, SavedJob.job_id == job_id)
    )
    if saved is None:
        raise AppError(404, "not_found", "That saved job wasn't found.")
    db.delete(saved)
    db.commit()


def saved_jobs(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(
        select(SavedJob, Job)
        .join(Job, Job.id == SavedJob.job_id)
        .where(SavedJob.user_id == user_id)
        .order_by(SavedJob.updated_at.desc())
    ).all()
    # Closed jobs stay in the user's history with their real status.
    return [
        {
            "job_id": j.id,
            "title": j.title,
            "company": j.company,
            "status": s.status,
            "job_status": j.status,
            "source_url": j.source_url,
            "updated_at": s.updated_at,
        }
        for s, j in rows
    ]
