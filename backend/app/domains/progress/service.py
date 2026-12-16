"""Progress (CLAUDE.md §3, §8): one honest view of the user's own activity.

Everything here is computed from stored records; nothing is estimated or invented. Learning
progress (roadmap tasks, practice) is kept separate from the confirmed profile, and interview
results are grouped so only like-for-like sessions are compared (same role, type, language
and rubric).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.coaching.models import PracticeAttempt
from app.domains.coaching.service import bank
from app.domains.interview.models import InterviewReport, InterviewSession, SessionState
from app.domains.learning.models import DocStatus, LearningDocument, LearningQuery
from app.domains.roadmap import service as roadmaps

SERIES_LIMIT = 10


def _interviews(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    sessions = db.scalars(
        select(InterviewSession)
        .where(
            InterviewSession.user_id == user_id,
            InterviewSession.state == SessionState.COMPLETED,
        )
        .order_by(InterviewSession.ended_at)
    ).all()
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for s in sessions:
        rep = db.scalars(
            select(InterviewReport)
            .where(InterviewReport.session_id == s.id, InterviewReport.reassessment_of.is_(None))
            .order_by(InterviewReport.created_at)
        ).first()
        if rep is None:
            continue
        sc = rep.body["scores"]
        key = (s.role_title, s.kind, s.language, rep.rubric_version)
        groups.setdefault(key, []).append(
            {
                "id": str(s.id),
                "ended_at": s.ended_at.isoformat() if s.ended_at else None,
                "difficulty": s.difficulty,
                "key_point_coverage": sc.get("key_point_coverage"),
                "answered": sc.get("answered"),
                "total": sc.get("total"),
            }
        )
    return [
        {
            "role_title": role,
            "kind": kind,
            "language": lang,
            "rubric_version": rubric,
            "sessions": items[-SERIES_LIMIT:],
        }
        for (role, kind, lang, rubric), items in groups.items()
    ]


def _practice(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    labels = {k: v["label"] for k, v in bank()["modes"].items()}
    rows = db.scalars(
        select(PracticeAttempt)
        .where(PracticeAttempt.user_id == user_id)
        .order_by(PracticeAttempt.created_at)
    ).all()
    by_mode: dict[str, list[PracticeAttempt]] = {}
    for a in rows:
        by_mode.setdefault(a.mode, []).append(a)
    out = []
    for mode, items in by_mode.items():
        first, last = items[0].metrics["communication"], items[-1].metrics["communication"]
        out.append(
            {
                "mode": mode,
                "label": labels.get(mode, mode),
                "attempts": len(items),
                "first": {
                    "filler_rate_per_100": first["filler_rate_per_100"],
                    "words": first["words"],
                },
                "latest": {
                    "filler_rate_per_100": last["filler_rate_per_100"],
                    "words": last["words"],
                },
                "last_at": items[-1].created_at.isoformat(),
            }
        )
    return out


def _learning(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=30)
    docs_ready = db.scalar(
        select(func.count())
        .select_from(LearningDocument)
        .where(LearningDocument.user_id == user_id, LearningDocument.status == DocStatus.READY)
    )
    searches = db.scalar(
        select(func.count())
        .select_from(LearningQuery)
        .where(LearningQuery.user_id == user_id, LearningQuery.created_at >= since)
    )
    return {"documents_ready": int(docs_ready or 0), "searches_last_30_days": int(searches or 0)}


def overview(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    return {
        "roadmaps": roadmaps.overview(db, user_id),
        "interviews": _interviews(db, user_id),
        "practice": _practice(db, user_id),
        "learning": _learning(db, user_id),
        "notes": [
            "Learning progress and practice show effort, not proven professional skill.",
            "Interview results are compared only within the same role, type, language and rubric.",
        ],
    }
