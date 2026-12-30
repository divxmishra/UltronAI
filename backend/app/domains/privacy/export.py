"""Personal data export (CLAUDE.md §16 "Export").

Builds one ZIP with:

- ``README.txt``: what is inside and what is deliberately left out;
- ``data_dictionary.json``: every exported table and column with its type;
- one JSON file per area (account, profile, resumes, career, roadmaps, interviews, practice,
  learning, support), rows serialised column by column with timestamps and provenance;
- ``files/``: the original resumes and learning documents the user uploaded.

Left out on purpose: password hashes, session and one-time tokens, storage keys, search
vectors and embeddings, internal security details (such as anonymised network data), provider
usage and other users' data. Rows are selected by the owner's id only.
"""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.storage import get_storage

FORMAT_VERSION = "export-v1"

# Column names never exported, whatever the table.
_SECRET = re.compile(r"(hash|token|secret|storage_key|embedding|search_vector|tsv)", re.I)
# Tables where only some columns are meaningful to the user.
_ONLY: dict[str, set[str]] = {
    "users": {
        "id",
        "email",
        "display_name",
        "role",
        "status",
        "email_verified_at",
        "created_at",
        "last_login_at",
    },
    "user_sessions": {"id", "user_agent", "created_at", "last_seen_at", "expires_at", "revoked_at"},
    "auth_identities": {"provider", "created_at"},
    "security_events": {"event_type", "created_at"},
    "email_deliveries": {"template", "status", "created_at", "sent_at"},
}


def _value(v: Any) -> Any:
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes | bytearray | memoryview):
        return None
    return v


def _columns(model: Any) -> list[Any]:
    table = model.__table__
    only = _ONLY.get(table.name)
    return [
        c
        for c in table.columns
        if (only is None or c.name in only) and not (only is None and _SECRET.search(c.name))
    ]


def _rows(rows: Sequence[Any], model: Any) -> list[dict[str, Any]]:
    cols = _columns(model)
    return [{c.name: _value(getattr(r, c.key, None)) for c in cols} for r in rows]


def _owned(db: Session, model: Any, user_id: uuid.UUID) -> list[Any]:
    q = select(model).where(model.user_id == user_id)
    if "created_at" in model.__table__.c:
        q = q.order_by(model.created_at)
    return list(db.scalars(q).all())


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    return stem[:80]


def _sections(db: Session, user_id: uuid.UUID) -> dict[str, dict[str, tuple[Any, list[Any]]]]:
    from app.domains.admin.models import FeedbackIssue
    from app.domains.auth.models import AuthIdentity, SecurityEvent, User, UserSession
    from app.domains.career.models import JobFeedback, MatchRecord, SavedJob
    from app.domains.coaching.models import PracticeAttempt
    from app.domains.email.models import EmailDelivery
    from app.domains.interview.models import (
        InterviewEvent,
        InterviewReport,
        InterviewSession,
        InterviewTurn,
        ReportDispute,
    )
    from app.domains.learning.models import (
        LearningDocument,
        LearningQuery,
        LearningQuiz,
        QuizAttempt,
    )
    from app.domains.privacy.models import RetentionSetting
    from app.domains.profile.models import (
        CareerGoal,
        Certification,
        Education,
        Experience,
        Profile,
        ProfileEvent,
        Project,
        Skill,
    )
    from app.domains.resume.models import Resume, ResumeVersion
    from app.domains.roadmap.models import Roadmap, RoadmapVersion, TaskProgress

    def own(model: Any) -> tuple[Any, list[Any]]:
        return model, _owned(db, model, user_id)

    user = db.get(User, user_id)
    sessions = _owned(db, InterviewSession, user_id)
    session_ids = [s.id for s in sessions]
    roadmaps = _owned(db, Roadmap, user_id)
    roadmap_ids = [r.id for r in roadmaps]

    def children(model: Any, column: Any, ids: list[uuid.UUID]) -> tuple[Any, list[Any]]:
        if not ids:
            return model, []
        return model, list(db.scalars(select(model).where(column.in_(ids))).all())

    return {
        "account": {
            "user": (User, [user] if user else []),
            "sessions": own(UserSession),
            "sign_in_methods": own(AuthIdentity),
            "security_events": own(SecurityEvent),
            "emails_sent": own(EmailDelivery),
            "retention_settings": own(RetentionSetting),
        },
        "profile": {
            "profile": own(Profile),
            "education": own(Education),
            "skills": own(Skill),
            "experience": own(Experience),
            "projects": own(Project),
            "certifications": own(Certification),
            "career_goals": own(CareerGoal),
            "history_and_provenance": own(ProfileEvent),
        },
        "resumes": {"resumes": own(Resume), "versions": own(ResumeVersion)},
        "career": {
            "saved_jobs": own(SavedJob),
            "job_feedback": own(JobFeedback),
            "match_scores": own(MatchRecord),
        },
        "roadmaps": {
            "roadmaps": (Roadmap, roadmaps),
            "versions": children(RoadmapVersion, RoadmapVersion.roadmap_id, roadmap_ids),
            "task_progress": own(TaskProgress),
        },
        "interviews": {
            "sessions": (InterviewSession, sessions),
            "questions_and_answers": children(InterviewTurn, InterviewTurn.session_id, session_ids),
            "session_events": children(InterviewEvent, InterviewEvent.session_id, session_ids),
            "reports": own(InterviewReport),
            "disputes": own(ReportDispute),
        },
        "practice": {"attempts": own(PracticeAttempt)},
        "learning": {
            "documents": own(LearningDocument),
            "questions_asked": own(LearningQuery),
            "quizzes": own(LearningQuiz),
            "quiz_attempts": own(QuizAttempt),
        },
        "support": {"feedback": own(FeedbackIssue)},
    }


README = """ULTRON AI personal data export ({version})
Created: {created}

What is inside
- data_dictionary.json: every table and column in this export, with its type.
- One JSON file per area: account, profile, resumes, career, roadmaps, interviews,
  practice, learning, support. Each row keeps its timestamps; profile history and
  provenance (source, evidence, your decisions) are in profile.json.
- files/: the original resumes and learning documents you uploaded.

Left out on purpose
- Password hashes, session tokens, one-time links and other secrets.
- Internal storage locations, search indexes and embeddings (they are derived
  from your documents, which are included as files).
- Internal security details and provider usage records.
- Anything that belongs to another person.

Raw audio is never recorded by ULTRON, so there is none to export.
"""


def build(db: Session, settings: Settings, user_id: uuid.UUID) -> bytes:
    from app.domains.learning.models import LearningDocument
    from app.domains.resume.models import ResumeVersion

    created = datetime.now(UTC).isoformat()
    sections = _sections(db, user_id)
    dictionary: dict[str, Any] = {"format": FORMAT_VERSION, "files": {}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for area, tables in sections.items():
            payload: dict[str, Any] = {}
            dictionary["files"][f"{area}.json"] = {}
            for name, (model, rows) in tables.items():
                payload[name] = _rows(rows, model)
                dictionary["files"][f"{area}.json"][name] = {
                    "table": model.__table__.name,
                    "columns": {c.name: str(c.type) for c in _columns(model)},
                }
            zf.writestr(f"{area}.json", json.dumps(payload, ensure_ascii=False, indent=2))

        storage = get_storage(settings.storage_dir, settings)
        files: list[dict[str, Any]] = []
        versions = db.scalars(
            select(ResumeVersion).where(
                ResumeVersion.user_id == user_id, ResumeVersion.storage_key.is_not(None)
            )
        ).all()
        docs = db.scalars(
            select(LearningDocument).where(
                LearningDocument.user_id == user_id, LearningDocument.storage_key.is_not(None)
            )
        ).all()
        sources: list[tuple[str, Any]] = [("resumes", v) for v in versions]
        sources += [("documents", d) for d in docs]
        for folder, row in sources:
            arc = f"files/{folder}/{row.id}_{_safe_name(row.filename)}"
            try:
                zf.writestr(arc, storage.get(row.storage_key))
                files.append({"path": arc, "record": str(row.id), "included": True})
            except (OSError, ValueError):
                files.append({"path": arc, "record": str(row.id), "included": False})
        dictionary["files"]["files/"] = files
        zf.writestr("data_dictionary.json", json.dumps(dictionary, ensure_ascii=False, indent=2))
        zf.writestr("README.txt", README.format(version=FORMAT_VERSION, created=created))
    return buf.getvalue()
