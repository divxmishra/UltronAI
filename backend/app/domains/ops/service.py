"""Incidents, maintenance mode and in-app notifications (CLAUDE.md §17, §19).

Notifications are computed from the user's own records on request; nothing new is stored
except preferences and the ids of notices the user dismissed. Each notice carries two titles:
``title`` for the signed-in page, and ``public_title`` with no names or details, used for
browser (system) notifications that may show on a lock screen.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domains.ops.models import Feature, Incident, IncidentStatus, NotificationState

CATEGORIES = ("recovery", "roadmap", "profile", "learning", "security", "system")
DISMISSED_LIMIT = 300
NEW_SIGN_IN_DAYS = 14
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

FEATURE_LABELS = {
    Feature.ALL: "ULTRON",
    Feature.ACCOUNTS: "Sign-in and accounts",
    Feature.CAREER: "Career Intelligence",
    Feature.INTERVIEWS: "Interview Studio",
    Feature.VOICE: "Voice interviews",
    Feature.LEARNING: "Learning Hub",
    Feature.EXPORTS: "Data exports",
}


def _now() -> datetime:
    return datetime.now(UTC)


# ── incidents ────────────────────────────────────────────────────────────────────────────


def _incident_out(i: Incident) -> dict[str, Any]:
    return {
        "id": str(i.id),
        "feature": i.feature,
        "feature_label": FEATURE_LABELS.get(Feature(i.feature), i.feature),
        "status": i.status,
        "message": i.message,
        "started_at": i.started_at.isoformat(),
        "updated_at": i.updated_at.isoformat(),
        "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
    }


def active_incidents(db: Session) -> list[Incident]:
    return list(
        db.scalars(
            select(Incident).where(Incident.resolved_at.is_(None)).order_by(Incident.started_at)
        ).all()
    )


def status(db: Session) -> dict[str, Any]:
    active = active_incidents(db)
    return {
        "maintenance": any(
            i.feature == Feature.ALL and i.status == IncidentStatus.MAINTENANCE for i in active
        ),
        "incidents": [_incident_out(i) for i in active],
    }


def maintenance_active(db: Session) -> bool:
    return (
        db.scalar(
            select(Incident.id).where(
                Incident.resolved_at.is_(None),
                Incident.feature == Feature.ALL,
                Incident.status == IncidentStatus.MAINTENANCE,
            )
        )
        is not None
    )


def list_incidents(db: Session, page: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Incident).order_by(Incident.started_at.desc()).offset(page * 50).limit(50)
    ).all()
    return [_incident_out(i) for i in rows]


def open_incident(
    db: Session, actor: str, feature: str, status_: str, message: str
) -> dict[str, Any]:
    from app.domains.admin.service import audit

    i = Incident(feature=feature, status=status_, message=message.strip(), created_by=actor)
    db.add(i)
    db.flush()
    audit(
        db,
        actor,
        "incident.open",
        "incident",
        str(i.id),
        {"feature": feature, "status": status_},
    )
    db.commit()
    return _incident_out(i)


def update_incident(
    db: Session,
    actor: str,
    incident_id: uuid.UUID,
    *,
    status_: str | None,
    message: str | None,
    resolve: bool,
) -> dict[str, Any]:
    from app.domains.admin.service import audit

    i = db.get(Incident, incident_id, with_for_update=True)
    if i is None:
        raise AppError(404, "not_found", "That incident doesn't exist.")
    if i.resolved_at is not None:
        raise AppError(409, "already_resolved", "This incident is already resolved.")
    changes: dict[str, Any] = {}
    if status_ and status_ != i.status:
        changes["status"] = status_
        i.status = status_
    if message and message.strip() != i.message:
        i.message = message.strip()
        changes["message_changed"] = True
    if resolve:
        i.resolved_at = _now()
        changes["resolved"] = True
    i.updated_at = _now()
    audit(db, actor, "incident.update", "incident", str(i.id), changes)
    db.commit()
    return _incident_out(i)


# ── notification preferences ─────────────────────────────────────────────────────────────


def _defaults() -> dict[str, Any]:
    return {"categories": dict.fromkeys(CATEGORIES, True), "browser": False, "quiet_hours": None}


def _state(db: Session, user_id: uuid.UUID, *, lock: bool = False) -> NotificationState:
    row = db.get(NotificationState, user_id, with_for_update=lock)
    if row is None:
        row = NotificationState(user_id=user_id, prefs=_defaults(), dismissed=[])
        db.add(row)
        db.flush()
    return row


def prefs_get(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    row = db.get(NotificationState, user_id)
    out = _defaults()
    if row is not None:
        out["categories"].update(row.prefs.get("categories", {}))
        out["browser"] = bool(row.prefs.get("browser", False))
        out["quiet_hours"] = row.prefs.get("quiet_hours")
    return out


def prefs_set(
    db: Session,
    user_id: uuid.UUID,
    categories: dict[str, bool],
    browser: bool,
    quiet_hours: dict[str, str] | None,
) -> dict[str, Any]:
    unknown = set(categories) - set(CATEGORIES)
    if unknown:
        raise AppError(422, "validation_error", "Unknown notification category.")
    if quiet_hours is not None and not (
        _HHMM.match(quiet_hours.get("start", "")) and _HHMM.match(quiet_hours.get("end", ""))
    ):
        raise AppError(422, "validation_error", "Quiet hours need a start and end time (HH:MM).")
    row = _state(db, user_id, lock=True)
    cats = _defaults()["categories"]
    cats.update(categories)
    row.prefs = {
        "categories": cats,
        "browser": browser,
        "quiet_hours": {"start": quiet_hours["start"], "end": quiet_hours["end"]}
        if quiet_hours
        else None,
    }
    row.updated_at = _now()
    db.commit()
    return prefs_get(db, user_id)


def dismiss(db: Session, user_id: uuid.UUID, ids: list[str]) -> int:
    row = _state(db, user_id, lock=True)
    current = list(row.dismissed)
    for i in ids:
        if i not in current:
            current.append(i)
    row.dismissed = current[-DISMISSED_LIMIT:]
    row.updated_at = _now()
    db.commit()
    return len(ids)


# ── notices ──────────────────────────────────────────────────────────────────────────────


def _notice(
    nid: str,
    category: str,
    title: str,
    public_title: str,
    link: str,
    at: datetime,
    action: str,
) -> dict[str, Any]:
    return {
        "id": nid,
        "category": category,
        "title": title,
        "public_title": public_title,
        "link": link,
        "action": action,
        "at": at.isoformat(),
    }


def notices(db: Session, user_id: uuid.UUID, current_session_id: uuid.UUID) -> dict[str, Any]:
    from app.domains.auth.models import UserSession
    from app.domains.auth.router import _describe_device
    from app.domains.interview.models import InterviewSession, SessionState
    from app.domains.learning.models import DocStatus, LearningDocument
    from app.domains.resume.models import ResumeVersion, VersionStatus
    from app.domains.roadmap import service as roadmap

    out: list[dict[str, Any]] = []
    for s in db.scalars(
        select(InterviewSession).where(
            InterviewSession.user_id == user_id,
            InterviewSession.state.in_((SessionState.PAUSED, SessionState.INTERRUPTED)),
        )
    ):
        out.append(
            _notice(
                f"interview:{s.id}:{s.state}",
                "recovery",
                f"Your {s.role_title} interview is paused. Resume or end it.",
                "An interview is waiting for you.",
                f"#/interview/session?id={s.id}",
                s.last_activity_at,
                "Open interview",
            )
        )
    for item in roadmap.overview(db, user_id):
        r = item["roadmap"]
        if not r:
            continue
        role, goal = item["goal"]["target_role"], item["goal"]["id"]
        link = f"#/career/roadmap?goal={goal}"
        if r["pending_proposal"]:
            out.append(
                _notice(
                    f"roadmap-proposal:{r['id']}",
                    "roadmap",
                    f"Your {role} roadmap has a change to review.",
                    "A roadmap change is ready to review.",
                    link,
                    _now(),
                    "Review",
                )
            )
        if r["overdue"]:
            day = _now().date().isoformat()
            out.append(
                _notice(
                    f"roadmap-overdue:{r['id']}:{day}",
                    "learning",
                    f"{r['overdue']} task{'s' if r['overdue'] != 1 else ''} in your {role} "
                    "roadmap are past their planned date.",
                    "Some learning tasks are past their planned date.",
                    link,
                    _now(),
                    "Open roadmap",
                )
            )
    for v in db.scalars(
        select(ResumeVersion).where(
            ResumeVersion.user_id == user_id, ResumeVersion.status == VersionStatus.REVIEW
        )
    ):
        out.append(
            _notice(
                f"resume-review:{v.id}",
                "profile",
                f"Suggestions from {v.filename} are ready to review.",
                "Resume suggestions are ready to review.",
                "#/profile/resume",
                v.created_at,
                "Review",
            )
        )
    for d in db.scalars(
        select(LearningDocument).where(
            LearningDocument.user_id == user_id, LearningDocument.status == DocStatus.FAILED
        )
    ):
        out.append(
            _notice(
                f"doc-failed:{d.id}",
                "learning",
                f"{d.filename} couldn't be processed. You can retry or remove it.",
                "A document couldn't be processed.",
                "#/learning",
                d.updated_at,
                "Open Learning Hub",
            )
        )
    since = _now() - timedelta(days=NEW_SIGN_IN_DAYS)
    for us in db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.created_at > since,
            UserSession.id != current_session_id,
            UserSession.revoked_at.is_(None),
        )
    ):
        out.append(
            _notice(
                f"sign-in:{us.id}",
                "security",
                f"New sign-in: {_describe_device(us.user_agent)}. Not you? Sign it out.",
                "New sign-in to your ULTRON account.",
                "#/settings",
                us.created_at,
                "Review devices",
            )
        )
    for i in active_incidents(db):
        label = FEATURE_LABELS.get(Feature(i.feature), i.feature)
        out.append(
            _notice(
                f"incident:{i.id}:{i.updated_at.isoformat()}",
                "system",
                f"{label}: {i.message}",
                f"{label}: service notice",
                "#/dashboard",
                i.updated_at,
                "",
            )
        )
    dismissed = set(
        db.scalars(
            select(NotificationState.dismissed).where(NotificationState.user_id == user_id)
        ).first()
        or []
    )
    items = sorted(
        (n for n in out if n["id"] not in dismissed), key=lambda n: n["at"], reverse=True
    )
    return {"items": items, "prefs": prefs_get(db, user_id)}
