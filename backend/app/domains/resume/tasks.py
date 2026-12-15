"""Background handler: extract a resume version and create review proposals."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core import jobs
from app.core.config import get_settings
from app.core.documents import DocumentError, extract
from app.core.errors import AppError
from app.core.storage import get_storage
from app.domains.profile import service as profile_service
from app.domains.profile.models import SourceKind
from app.domains.resume import parser
from app.domains.resume.models import ResumeVersion, VersionStatus


@jobs.handler("resume.extract")
def extract_resume(db: Session, job: jobs.BackgroundJob) -> None:
    version = db.get(ResumeVersion, uuid.UUID(job.payload["version_id"]))
    if version is None or version.status not in (VersionStatus.UPLOADED, VersionStatus.PROCESSING):
        return  # deleted meanwhile, or already processed: idempotent no-op
    version.status = VersionStatus.PROCESSING
    db.commit()
    try:
        if not version.storage_key:
            raise DocumentError("missing", "The file is no longer stored.")
        data = get_storage(get_settings().storage_dir).get(version.storage_key)
        segments = extract(data, version.kind)
    except DocumentError as exc:
        version.status = VersionStatus.FAILED
        version.error_code = exc.code
        version.error_message = exc.message[:300]
        db.commit()
        return
    except OSError:
        raise jobs.RetryableError("storage") from None
    text = "\n".join(s.text for s in segments)
    version.extracted_text = text
    version.extractor = parser.EXTRACTOR
    created = 0
    for p in parser.parse(text):
        try:
            row = profile_service.propose_fact(
                db,
                profile_service.kind(p.kind),
                version.user_id,
                p.values,
                source=SourceKind.RESUME,
                source_ref=version.id,
                excerpt=p.excerpt,
                confidence=p.confidence,
                uncertain=p.uncertain,
            )
        except AppError:
            continue  # a fragment that doesn't validate is skipped, not guessed into shape
        if row is not None:
            created += 1
    version.proposals_created = created
    version.status = VersionStatus.REVIEW if created else VersionStatus.DONE
    version.processed_at = datetime.now(UTC)
    db.commit()
