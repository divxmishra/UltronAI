"""Job ingestion: adapter output → exclusions → normalisation → dedup → upsert → status.

Adapters fetch only from sources whose access method is approved (CLAUDE.md §7, §15).
A failing source never produces listings; it records the failure and its health degrades.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.domains.career.catalog import match_role
from app.domains.career.models import (
    Job,
    JobSource,
    JobStatus,
    JobStatusEvent,
    SourceHealth,
    SourceRun,
    SourceState,
)

log = get_logger(__name__)


@dataclass(frozen=True)
class Posting:
    """What an adapter returns. Only fields the source actually provides are filled."""

    external_id: str
    url: str
    company: str
    title: str
    description: str = ""
    city: str | None = None
    country: str | None = None
    work_mode: str | None = None
    job_type: str | None = None
    salary_text: str | None = None
    posted_at: datetime | None = None
    requirements: dict[str, Any] = field(default_factory=dict)


class SourceError(Exception):
    def __init__(self, category: str, message: str = "") -> None:
        super().__init__(message or category)
        self.category = category  # network | http_4xx | http_5xx | restricted | parse


class Adapter(Protocol):
    def fetch(self, source: JobSource) -> Iterable[Posting]: ...


# --- exclusion rules (CLAUDE.md §7) --------------------------------------------------------

_GOVERNMENT = re.compile(
    r"\b(government of india|govt\.? (job|of)|public sector undertaking|psu recruitment|"
    r"ministry of|state government|upsc|ssc cgl|railway recruitment|sarkari)\b",
    re.I,
)
_COMMISSION = re.compile(
    r"\b(commission[- ]only|commission based only|no fixed (salary|pay))\b", re.I
)
_UNPAID = re.compile(r"\b(unpaid|without (salary|pay|stipend)|no (salary|stipend))\b", re.I)
_FEES = re.compile(
    r"\b(registration fee|training fee|application fee|security deposit|refundable deposit|"
    r"pay (a|the) fee|joining fee|processing fee)\b",
    re.I,
)
_INDIA = re.compile(
    r"\b(india|bengaluru|bangalore|mumbai|delhi|new delhi|gurugram|gurgaon|noida|hyderabad|"
    r"chennai|pune|kolkata|ahmedabad|jaipur|kochi|chandigarh|indore|coimbatore|"
    r"thiruvananthapuram|lucknow|bhubaneswar|nagpur|vadodara|mysuru|mysore|visakhapatnam)\b",
    re.I,
)


def exclusion_reason(p: Posting) -> str | None:
    text = f"{p.title}\n{p.company}\n{p.description}\n{p.salary_text or ''}"
    if _GOVERNMENT.search(text):
        return "government_or_public_sector"
    if _COMMISSION.search(text):
        return "commission_only"
    if _FEES.search(text):
        return "requires_fee"
    # Unpaid internships are allowed; unpaid full-time employment is not.
    if p.job_type != "internship" and _UNPAID.search(text):
        return "unpaid_full_time"
    return None


def in_india(p: Posting) -> bool:
    if p.country:
        return p.country.strip().lower() in {"india", "in", "ind"}
    return bool(_INDIA.search(f"{p.city or ''} {p.title}"))


def compensation(p: Posting) -> str:
    if p.salary_text:
        return "disclosed"
    if p.job_type == "internship" and _UNPAID.search(p.description or ""):
        return "unpaid"
    return "unknown"  # never inferred as paid


# --- normalisation & dedup ----------------------------------------------------------------


def norm_key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", text.lower()).split())


_COMPANY_SUFFIX = re.compile(r"\b(private|pvt|limited|ltd|llp|inc|technologies|technology)\b")


def company_key(name: str) -> str:
    return " ".join(_COMPANY_SUFFIX.sub(" ", norm_key(name)).split()) or norm_key(name)


def dedup_key(p: Posting) -> str:
    """Company + normalised title + location/work mode. Description similarity is checked
    separately so genuinely distinct vacancies that share a title are not merged."""
    blob = "|".join(
        [company_key(p.company), norm_key(p.title), norm_key(p.city or ""), p.work_mode or ""]
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def _shingles(text: str) -> set[str]:
    words = norm_key(text).split()
    return {" ".join(words[i : i + 3]) for i in range(max(0, len(words) - 2))}


def similar(a: str, b: str, threshold: float = 0.8) -> bool:
    sa, sb = _shingles(a), _shingles(b)
    if not sa or not sb:
        return not sa and not sb
    return len(sa & sb) / len(sa | sb) >= threshold


# --- run -----------------------------------------------------------------------------------

HEALTH_FAILING_AFTER = 3


def _set_status(db: Session, job: Job, status: str, evidence: str) -> None:
    if job.status != status:
        job.status = status
        db.add(JobStatusEvent(job_id=job.id, status=status, evidence=evidence[:300]))


def run_source(db: Session, source: JobSource, adapter: Adapter) -> SourceRun:
    if source.state != SourceState.APPROVED:
        raise PermissionError(f"source {source.key} is not approved (state={source.state})")
    now = datetime.now(UTC)
    run = SourceRun(source_id=source.id)
    db.add(run)
    db.flush()
    source.last_run_at = now
    try:
        postings = list(adapter.fetch(source))
    except SourceError as exc:
        run.outcome = "failed"
        run.error_category = exc.category
        run.finished_at = datetime.now(UTC)
        source.consecutive_failures += 1
        source.health = (
            SourceHealth.RESTRICTED
            if exc.category == "restricted"
            else SourceHealth.FAILING
            if source.consecutive_failures >= HEALTH_FAILING_AFTER
            else SourceHealth.DEGRADED
        )
        if exc.category == "restricted":
            source.state = SourceState.PAUSED  # stop immediately; a human must review
        log.warning(
            "job source failed", extra={"fields": {"source": source.key, "category": exc.category}}
        )
        db.commit()
        return run

    seen: set[str] = set()
    for p in postings:
        run.fetched += 1
        if not in_india(p) or exclusion_reason(p):
            run.excluded += 1
            continue
        seen.add(p.external_id)
        key = dedup_key(p)
        role = match_role(p.title)
        job = db.scalar(
            select(Job).where(Job.source_id == source.id, Job.external_id == p.external_id)
        )
        if job is None:
            dup = next(
                (
                    j
                    for j in db.scalars(
                        select(Job).where(Job.dedup_key == key, Job.duplicate_of.is_(None))
                    )
                    if similar(j.description or "", p.description)
                ),
                None,
            )
            job = Job(
                source_id=source.id,
                external_id=p.external_id,
                source_url=p.url,
                company=p.company,
                company_key=company_key(p.company),
                title=p.title,
                role_slug=role.slug if role else None,
                description=p.description,
                city=p.city,
                work_mode=p.work_mode,
                job_type=p.job_type,
                salary_text=p.salary_text,
                compensation=compensation(p),
                requirements=p.requirements,
                posted_at=p.posted_at,
                last_verified_at=now,
                status=JobStatus.UNKNOWN,
                dedup_key=key,
                duplicate_of=dup.id if dup else None,
            )
            db.add(job)
            db.flush()
            run.created += 1
            if dup:
                run.duplicates += 1
        else:
            job.title, job.description, job.city = p.title, p.description, p.city
            job.work_mode, job.salary_text = p.work_mode, p.salary_text
            job.compensation = compensation(p)
            job.requirements = p.requirements
            job.last_verified_at = now
            run.updated += 1
        # Present in the source's current listing = evidence it is open right now.
        _set_status(db, job, JobStatus.ACTIVE, f"Listed by {source.name} on {now:%Y-%m-%d}")

    # Jobs that disappeared from a complete listing are closed, with evidence.
    for job in db.scalars(
        select(Job).where(Job.source_id == source.id, Job.status == JobStatus.ACTIVE)
    ):
        if job.external_id not in seen:
            _set_status(
                db, job, JobStatus.CLOSED, f"No longer listed by {source.name} on {now:%Y-%m-%d}"
            )
            run.closed += 1

    run.outcome = "succeeded"
    run.finished_at = datetime.now(UTC)
    source.last_success_at = run.finished_at
    source.consecutive_failures = 0
    source.health = SourceHealth.HEALTHY
    db.commit()
    return run


def expire_stale(db: Session, days: int = 30) -> int:
    """Jobs not re-verified for ``days`` become 'unknown' (not 'active') — never guessed."""
    from datetime import timedelta

    cutoff = datetime.now(UTC) - timedelta(days=days)
    n = 0
    for job in db.scalars(
        select(Job).where(Job.status == JobStatus.ACTIVE, Job.last_verified_at < cutoff)
    ):
        _set_status(db, job, JobStatus.UNKNOWN, f"Not re-verified in {days} days")
        n += 1
    db.commit()
    return n
