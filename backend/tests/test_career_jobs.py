"""Job ingestion, exclusions, status evidence, dedup, source failure and career API."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import new_session
from app.domains.career import ingest
from app.domains.career.ingest import Posting, SourceError
from app.domains.career.models import (
    Job,
    JobSource,
    JobStatus,
    JobStatusEvent,
    SourceHealth,
    SourceState,
)
from tests.auth_helpers import API, register_and_verify
from tests.conftest import Outbox

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("clean_db")]

DESC = "Analyse sales data with SQL and Excel. Build weekly dashboards for the operations team."


class FakeAdapter:
    def __init__(self, postings: list[Posting] | None = None, error: str | None = None) -> None:
        self.postings = postings or []
        self.error = error

    def fetch(self, source: JobSource) -> Iterable[Posting]:
        if self.error:
            raise SourceError(self.error)
        return list(self.postings)


def _source(state: str = SourceState.APPROVED) -> Any:
    with new_session() as db:
        s = JobSource(
            key=f"test-{datetime.now(UTC).timestamp()}",
            name="Test Board",
            domain="example.test",
            adapter="fake",
            method="official_api",
            state=state,
        )
        db.add(s)
        db.commit()
        return s.id


def _run(source_id: Any, adapter: FakeAdapter) -> Any:
    with new_session() as db:
        src = db.get(JobSource, source_id)
        assert src is not None
        run = ingest.run_source(db, src, adapter)
        return {
            k: getattr(run, k)
            for k in (
                "outcome",
                "fetched",
                "created",
                "excluded",
                "duplicates",
                "closed",
                "error_category",
            )
        }


def P(ext: str, **kw: Any) -> Posting:
    base: dict[str, Any] = dict(
        external_id=ext,
        url=f"https://example.test/jobs/{ext}",
        company="Acme Pvt Ltd",
        title="Data Analyst",
        description=DESC,
        city="Pune",
        country="India",
        work_mode="hybrid",
        job_type="full_time",
        posted_at=datetime.now(UTC) - timedelta(days=2),
    )
    base.update(kw)
    return Posting(**base)


def test_exclusion_rules() -> None:
    assert (
        ingest.exclusion_reason(P("1", description="Pay a registration fee of Rs 500"))
        == "requires_fee"
    )
    assert ingest.exclusion_reason(P("2", company="Ministry of Railways")) is not None
    assert ingest.exclusion_reason(P("3", description="Commission-only role")) == "commission_only"
    assert (
        ingest.exclusion_reason(P("4", description="This is an unpaid position"))
        == "unpaid_full_time"
    )
    # Unpaid internships are not excluded
    assert (
        ingest.exclusion_reason(P("5", job_type="internship", description="Unpaid internship"))
        is None
    )
    assert ingest.compensation(P("6")) == "unknown"  # never inferred as paid
    assert ingest.compensation(P("7", salary_text="₹4-6 LPA")) == "disclosed"
    assert not ingest.in_india(P("8", country="United States", city="Austin"))


def test_unapproved_source_cannot_run() -> None:
    sid = _source(SourceState.PROPOSED)
    with new_session() as db:
        src = db.get(JobSource, sid)
        with pytest.raises(PermissionError):
            ingest.run_source(db, src, FakeAdapter([P("1")]))  # type: ignore[arg-type]


def test_ingest_status_evidence_and_closing() -> None:
    sid = _source()
    r = _run(
        sid,
        FakeAdapter(
            [
                P("1"),
                P("2", title="Backend Developer", description="APIs"),
                P("3", description="Registration fee required"),
            ]
        ),
    )
    assert r["created"] == 2 and r["excluded"] == 1 and r["outcome"] == "succeeded"
    with new_session() as db:
        jobs = {j.external_id: j for j in db.scalars(select(Job))}
        assert jobs["1"].status == JobStatus.ACTIVE
        assert jobs["1"].role_slug == "data-analyst"
        ev = db.scalars(select(JobStatusEvent).where(JobStatusEvent.job_id == jobs["1"].id)).all()
        assert ev and "Listed by Test Board" in ev[0].evidence
    # Job 2 disappears from the source → closed with evidence, kept for history
    r = _run(sid, FakeAdapter([P("1")]))
    assert r["closed"] == 1
    with new_session() as db:
        j2 = db.scalar(select(Job).where(Job.external_id == "2"))
        assert j2 is not None and j2.status == JobStatus.CLOSED


def test_stale_jobs_become_unknown_not_active() -> None:
    sid = _source()
    _run(sid, FakeAdapter([P("1")]))
    with new_session() as db:
        j = db.scalar(select(Job))
        assert j is not None
        j.last_verified_at = datetime.now(UTC) - timedelta(days=40)
        db.commit()
        assert ingest.expire_stale(db) == 1
        db.refresh(j)
        assert j.status == JobStatus.UNKNOWN


def test_dedup_merges_only_true_duplicates() -> None:
    a, b = _source(), _source()
    _run(a, FakeAdapter([P("1")]))
    r = _run(
        b,
        FakeAdapter(
            [
                P("x", company="ACME Private Limited"),
                P("y", description="Completely different duties: field sales visits."),
            ]
        ),
    )
    assert r["created"] == 2 and r["duplicates"] == 1
    with new_session() as db:
        dup = db.scalar(select(Job).where(Job.external_id == "x"))
        distinct = db.scalar(select(Job).where(Job.external_id == "y"))
        assert dup is not None and dup.duplicate_of is not None
        assert distinct is not None and distinct.duplicate_of is None


def test_source_failure_fabricates_nothing_and_restricted_pauses() -> None:
    sid = _source()
    r = _run(sid, FakeAdapter(error="network"))
    assert r["outcome"] == "failed" and r["created"] == 0
    with new_session() as db:
        assert db.scalar(select(Job)) is None
        src = db.get(JobSource, sid)
        assert src is not None and src.health == SourceHealth.DEGRADED
    _run(sid, FakeAdapter(error="restricted"))
    with new_session() as db:
        src = db.get(JobSource, sid)
        assert src is not None
        assert src.health == SourceHealth.RESTRICTED and src.state == SourceState.PAUSED


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def test_jobs_api_honest_when_no_sources(client: TestClient, outbox: Outbox) -> None:
    register_and_verify(client, outbox, "nojobs@example.com")
    body = client.get(f"{API}/career/jobs").json()
    assert body["jobs"] == [] and body["sources_available"] == 0
    assert "verified" in body["message"]


def test_jobs_api_filters_ineligible_and_hidden(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "jobs@example.com")
    for s in ("SQL", "Excel", "Statistics", "Power BI"):
        _req(client, t, "POST", "/profile/skills", {"name": s})
    sid = _source()
    _run(
        sid,
        FakeAdapter(
            [
                P("ok"),
                P(
                    "senior",
                    title="Senior Data Analyst",
                    description="Lead analytics. " + DESC + " x",
                    requirements={"min_experience_months": 60},
                ),
                P(
                    "other",
                    company="Globex",
                    title="Data Analyst",
                    city="Mumbai",
                    description="Reports",
                ),
            ]
        ),
    )
    body = client.get(f"{API}/career/jobs").json()
    ids = {j["title"] + "@" + j["company"] for j in body["jobs"]}
    assert "Senior Data Analyst@Acme Pvt Ltd" not in ids  # hard mismatch filtered out
    assert "Data Analyst@Acme Pvt Ltd" in ids
    job = next(j for j in body["jobs"] if j["company"] == "Acme Pvt Ltd")
    assert job["status"] == "active" and job["source"]["url"].startswith("https://")
    assert job["match"]["formula_version"] == "match-v1"
    globex = next(j for j in body["jobs"] if j["company"] == "Globex")
    assert (
        _req(
            client, t, "POST", f"/career/jobs/{globex['id']}/feedback", {"kind": "hide_company"}
        ).status_code
        == 204
    )
    titles = [j["company"] for j in client.get(f"{API}/career/jobs").json()["jobs"]]
    assert "Globex" not in titles
    # Threshold applies on top of eligibility
    assert client.get(f"{API}/career/jobs?min_score=100").json()["jobs"] == []
    # Saved jobs: manual status only
    assert (
        _req(client, t, "PUT", f"/career/saved/{job['id']}", {"status": "applied"}).status_code
        == 204
    )
    saved = client.get(f"{API}/career/saved").json()
    assert saved[0]["status"] == "applied"


def test_career_overview_and_score_history(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "ov@example.com")
    _req(client, t, "POST", "/goals", {"target_role": "Data Analyst"})
    ov = client.get(f"{API}/career/overview").json()
    assert ov["catalogue"]["review_state"] == "draft"
    first = ov["goals"][0]["score"]
    assert ov["suggestions"] == []  # no evidence → no suggestions
    _req(client, t, "POST", "/profile/skills", {"name": "SQL"})
    fit = client.get(f"{API}/career/roles/data-analyst/fit").json()
    assert fit["result"]["score"] > first
    assert [h["score"] for h in fit["history"]][:2] == [fit["result"]["score"], first]
    # Unchanged inputs do not add history rows
    again = client.get(f"{API}/career/roles/data-analyst/fit").json()
    assert len(again["history"]) == len(fit["history"])
    assert client.get(f"{API}/career/roles/nope/fit").status_code == 404
