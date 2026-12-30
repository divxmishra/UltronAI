"""Resume upload, processing and deletion (CLAUDE.md §6).

Upload → validate (signature, size, structure) → store privately → queue extraction →
extract text → rule-based proposals → user review → confirm → provenance kept.

Deleting a resume removes the stored files, the extracted text, every pending or rejected
suggestion from it, and confirmed facts that came *only* from it (evidence level
"document"). Facts the user added or edited (evidence level "declared") are kept; their
link to the deleted resume is cleared.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.config import Settings
from app.core.documents import DocumentError, detect
from app.core.errors import AppError
from app.core.storage import get_storage
from app.domains.profile import service as profile_service
from app.domains.profile.models import EvidenceLevel, ProfileEvent, ReviewState, SourceKind
from app.domains.resume.models import Resume, ResumeVersion, VersionStatus

ALLOWED = {"pdf", "docx", "pptx", "txt", "md"}
MAX_RESUMES = 20
MAX_VERSIONS = 20


def safe_filename(name: str | None) -> str:
    base = (name or "resume").replace("\\", "/").split("/")[-1]
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip(" ._") or "resume"
    return base[:200]


def _resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
    r = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
    if r is None:
        raise AppError(404, "not_found", "That resume wasn't found.")
    return r


def upload(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    data: bytes,
    filename: str | None,
    title: str | None,
    resume_id: uuid.UUID | None = None,
) -> ResumeVersion:
    if len(data) > settings.max_resume_bytes:
        raise AppError(
            413,
            "payload_too_large",
            f"Resumes can be up to {settings.max_resume_bytes // (1024 * 1024)} MB.",
        )
    try:
        kind = detect(data, ALLOWED)
    except DocumentError as exc:
        raise AppError(415 if exc.code == "unsupported" else 422, exc.code, exc.message) from None

    if resume_id is not None:
        resume = _resume(db, user_id, resume_id)
    else:
        count = db.scalar(select(func.count()).select_from(Resume).where(Resume.user_id == user_id))
        if (count or 0) >= MAX_RESUMES:
            raise AppError(409, "limit_reached", f"You can keep up to {MAX_RESUMES} resumes.")
        clean_title = " ".join((title or "").split())[:120] or "My resume"
        resume = Resume(user_id=user_id, title=clean_title)
        db.add(resume)
        db.flush()
    latest = db.scalar(
        select(func.max(ResumeVersion.version)).where(ResumeVersion.resume_id == resume.id)
    )
    if (latest or 0) >= MAX_VERSIONS:
        raise AppError(409, "limit_reached", f"A resume can have up to {MAX_VERSIONS} versions.")
    storage = get_storage(settings.storage_dir, settings)
    key = storage.put("resumes", data)
    version = ResumeVersion(
        resume_id=resume.id,
        user_id=user_id,
        version=(latest or 0) + 1,
        filename=safe_filename(filename),
        kind=kind,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=key,
        status=VersionStatus.UPLOADED,
    )
    db.add(version)
    db.flush()
    jobs.enqueue(
        db,
        "resume.extract",
        {"version_id": str(version.id)},
        user_id=user_id,
        key=f"resume.extract:{version.id}",
        priority=50,
    )
    db.commit()
    return version


def list_resumes(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    resumes = db.scalars(
        select(Resume).where(Resume.user_id == user_id).order_by(Resume.created_at.desc())
    ).all()
    out = []
    for r in resumes:
        versions = db.scalars(
            select(ResumeVersion)
            .where(ResumeVersion.resume_id == r.id)
            .order_by(ResumeVersion.version.desc())
        ).all()
        out.append({"resume": r, "versions": [refresh_status(db, v) for v in versions]})
    db.commit()
    return out


def pending_for(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> int:
    total = 0
    for fk in profile_service.KINDS.values():
        total += (
            db.scalar(
                select(func.count())
                .select_from(fk.model)
                .where(
                    fk.model.user_id == user_id,
                    fk.model.source_ref == version_id,
                    fk.model.review_state == ReviewState.PROPOSED,
                )
            )
            or 0
        )
    return total


def refresh_status(db: Session, v: ResumeVersion) -> ResumeVersion:
    if v.status == VersionStatus.REVIEW and pending_for(db, v.user_id, v.id) == 0:
        v.status = VersionStatus.DONE
    return v


def get_version(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> ResumeVersion:
    v = db.scalar(
        select(ResumeVersion).where(
            ResumeVersion.id == version_id, ResumeVersion.user_id == user_id
        )
    )
    if v is None:
        raise AppError(404, "not_found", "That resume wasn't found.")
    return refresh_status(db, v)


def read_file(
    db: Session, settings: Settings, user_id: uuid.UUID, version_id: uuid.UUID
) -> tuple[ResumeVersion, bytes]:
    v = get_version(db, user_id, version_id)
    if not v.storage_key:
        raise AppError(404, "not_found", "The file is no longer stored.")
    return v, get_storage(settings.storage_dir, settings).get(v.storage_key)


def rename(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID, title: str) -> Resume:
    r = _resume(db, user_id, resume_id)
    r.title = " ".join(title.split())[:120] or r.title
    db.commit()
    return r


def retry(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> ResumeVersion:
    v = get_version(db, user_id, version_id)
    if v.status != VersionStatus.FAILED:
        raise AppError(409, "conflict", "Only a failed upload can be retried.")
    v.status = VersionStatus.UPLOADED
    v.error_code = v.error_message = None
    jobs.enqueue(
        db,
        "resume.extract",
        {"version_id": str(v.id)},
        user_id=user_id,
        key=f"resume.extract:{v.id}:retry:{uuid.uuid4().hex[:8]}",
        priority=50,
    )
    db.commit()
    return v


def delete_resume(
    db: Session, settings: Settings, user_id: uuid.UUID, resume_id: uuid.UUID
) -> dict[str, int]:
    resume = _resume(db, user_id, resume_id)
    versions = db.scalars(select(ResumeVersion).where(ResumeVersion.resume_id == resume.id)).all()
    ids = [v.id for v in versions]
    removed = kept = 0
    for fk in profile_service.KINDS.values():
        rows = (
            db.scalars(
                select(fk.model).where(fk.model.user_id == user_id, fk.model.source_ref.in_(ids))
            ).all()
            if ids
            else []
        )
        for row in rows:
            exclusive = row.review_state != ReviewState.CONFIRMED or (
                row.evidence_level == EvidenceLevel.DOCUMENT
            )
            if exclusive:
                db.add(
                    ProfileEvent(
                        user_id=user_id,
                        entity_type=fk.name,
                        entity_id=row.id,
                        action="delete",
                        source_kind=SourceKind.RESUME,
                        before=profile_service.snapshot(fk, row),
                        after=None,
                    )
                )
                db.delete(row)
                removed += 1
            else:
                row.source_ref = None
                row.source_excerpt = None
                kept += 1
    storage = get_storage(settings.storage_dir, settings)
    for v in versions:
        if v.storage_key:
            storage.delete(v.storage_key)
    db.delete(resume)  # cascades versions (and their extracted text)
    db.commit()
    return {"facts_removed": removed, "facts_kept": kept}
