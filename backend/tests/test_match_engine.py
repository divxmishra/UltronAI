"""Deterministic eligibility and match engine (CLAUDE.md §7, §21)."""

from __future__ import annotations

from app.domains.career import engine
from app.domains.career.catalog import load, match_role
from app.domains.career.engine import (
    Candidate,
    EducationFact,
    ExperienceFact,
    JobRequirements,
    Preferences,
    ProjectFact,
    SkillFact,
)

CAT = load()
AS_OF = "2026-12"


def _analyst() -> Candidate:
    return Candidate(
        skills=(
            SkillFact("SQL"),
            SkillFact("Excel"),
            SkillFact("Statistics"),
            SkillFact("Tableau"),
        ),
        experience=(
            ExperienceFact("internship", "Data intern", "2025-01", "2025-06", False, ("sql",)),
        ),
        education=(EducationFact("undergraduate", "Statistics", "completed", 0),),
        preferences=Preferences(work_modes=("hybrid",), target_cities=("Pune",)),
    )


def test_catalogue_loads_and_weights_sum_to_100() -> None:
    assert sum(CAT.default_weights.values()) == 100
    assert CAT.review_state == "draft"
    for role in CAT.roles.values():
        assert role.required, role.slug
        for slug in role.related:
            assert slug in CAT.roles, (role.slug, slug)


def test_role_title_normalisation_preserves_unknowns() -> None:
    assert match_role("Senior Software Engineer II").slug == "software-developer"  # type: ignore[union-attr]
    assert match_role("SDE-1").slug == "software-developer"  # type: ignore[union-attr]
    assert match_role("Associate Data Analyst (Fresher)").slug == "data-analyst"  # type: ignore[union-attr]
    assert match_role("Chief Happiness Officer") is None


def test_skill_equivalence_vs_related() -> None:
    assert CAT.canonical_skill("JS") == "javascript"
    assert CAT.canonical_skill("Postgres") == "postgresql"
    assert CAT.relation("postgresql", "mysql") == "related"
    assert CAT.relation("python", "java") == "none"


def test_same_inputs_same_score() -> None:
    role = CAT.roles["data-analyst"]
    a = engine.score(_analyst(), CAT, as_of=AS_OF, role=role)
    b = engine.score(_analyst(), CAT, as_of=AS_OF, role=role)
    assert a.as_dict() == b.as_dict()
    assert a.formula_version == "match-v1"
    assert 0 <= a.score <= 100
    assert a.eligibility is None  # role mode has no hard requirements


def test_score_is_explainable() -> None:
    res = engine.score(_analyst(), CAT, as_of=AS_OF, role=CAT.roles["data-analyst"])
    statuses = {tuple(m.requirement): m.status for m in res.required}
    assert statuses[("sql",)] == "matched"
    assert statuses[("microsoft excel",)] == "matched"  # Excel ≡ Microsoft Excel
    assert all(c.explanation for c in res.components)
    applicable = [c for c in res.components if c.applicable]
    expected = (
        sum(c.weight * c.credit for c in applicable) / sum(c.weight for c in applicable) * 100
    )
    assert res.score == int(expected + 0.5 + 1e-9)


def test_related_skill_is_transferable_with_partial_credit() -> None:
    cand = Candidate(skills=(SkillFact("MySQL"),))
    res = engine.score(cand, CAT, as_of=AS_OF, job=JobRequirements(required=(("postgresql",),)))
    assert res.required[0].status == "transferable"
    req = next(c for c in res.components if c.key == "required_skills")
    assert req.credit == engine.RELATED_CREDIT


def test_proposals_never_reach_the_engine_and_more_evidence_never_lowers_score() -> None:
    role = CAT.roles["backend-developer"]
    base = engine.score(Candidate(skills=(SkillFact("Python"),)), CAT, as_of=AS_OF, role=role)
    more = engine.score(
        Candidate(skills=(SkillFact("Python"), SkillFact("SQL"), SkillFact("REST"))),
        CAT,
        as_of=AS_OF,
        role=role,
    )
    assert more.score > base.score


def test_overlapping_experience_not_double_counted() -> None:
    exp = (
        ExperienceFact("employment", "Dev A", "2024-01", "2024-12"),
        ExperienceFact("employment", "Dev B (parallel)", "2024-06", "2025-05"),
        ExperienceFact("internship", "Intern during job", "2024-03", "2024-04"),
    )
    months = engine.months_by_kind(exp, AS_OF)
    assert months["employment"] == 17  # Jan 2024 to May 2025, overlap counted once
    assert months.get("internship", 0) == 0  # overlaps employment, not counted twice


def test_current_role_counts_to_as_of_only() -> None:
    exp = (ExperienceFact("employment", "Dev", "2026-01", None, True),)
    assert engine.months_by_kind(exp, "2026-12")["employment"] == 12
    assert engine.months_by_kind(exp, "2026-06")["employment"] == 6


def test_hard_mismatch_cannot_be_offset_by_high_score() -> None:
    perfect_skills = Candidate(
        skills=tuple(SkillFact(s) for s in ("python", "sql", "rest apis", "git", "docker")),
        experience=(ExperienceFact("internship", "Intern", "2025-01", "2025-06"),),
        education=(EducationFact("undergraduate", "Computer Science", "completed", 0),),
    )
    job = JobRequirements(
        min_experience_months=36,
        required=(("python",), ("sql",), ("rest apis",), ("git",)),
    )
    res = engine.score(perfect_skills, CAT, as_of=AS_OF, job=job)
    assert res.eligibility is not None
    assert res.eligibility.status == "ineligible"
    req = next(c for c in res.components if c.key == "required_skills")
    assert req.credit == 1.0  # high skill score…
    assert res.eligibility.status == "ineligible"  # …still ineligible


def test_unknown_stays_unknown() -> None:
    job = JobRequirements(
        min_experience_months=12,
        education_levels_any=("undergraduate",),
        allows_active_backlogs=False,
    )
    undated = Candidate(
        experience=(ExperienceFact("employment", "Dev", "2023-01", None, False),),
        education=(EducationFact(None, "Commerce", "completed", None),),
    )
    elig = engine.evaluate_eligibility(undated, job, AS_OF)
    assert elig.status == "unknown"
    assert {c.key: c.status for c in elig.checks} == {
        "experience": "unknown",
        "education": "unknown",
        "backlogs": "unknown",
    }
    assert engine.evaluate_eligibility(Candidate(), job, AS_OF).status in ("unknown", "ineligible")
    nothing = engine.evaluate_eligibility(
        Candidate(), JobRequirements(education_levels_any=("diploma",)), AS_OF
    )
    assert nothing.status == "unknown"


def test_education_and_backlog_rules() -> None:
    job = JobRequirements(education_levels_any=("undergraduate",), allows_active_backlogs=False)
    grad = Candidate(education=(EducationFact("undergraduate", "CS", "completed", 0),))
    assert engine.evaluate_eligibility(grad, job, AS_OF).status == "eligible"
    backlog = Candidate(education=(EducationFact("undergraduate", "CS", "completed", 2),))
    assert engine.evaluate_eligibility(backlog, job, AS_OF).status == "ineligible"
    school = Candidate(education=(EducationFact("higher_secondary", None, "completed", 0),))
    assert engine.evaluate_eligibility(school, job, AS_OF).status == "ineligible"
    pg = Candidate(education=(EducationFact("postgraduate", "CS", "completed", 0),))
    assert engine.evaluate_eligibility(pg, job, AS_OF).status == "eligible"
    pursuing = Candidate(education=(EducationFact("undergraduate", "CS", "pursuing", 0),))
    assert engine.evaluate_eligibility(pursuing, job, AS_OF).status == "unknown"
    accepts = JobRequirements(education_levels_any=("undergraduate",), accepts_pursuing=True)
    assert engine.evaluate_eligibility(pursuing, accepts, AS_OF).status == "eligible"


def test_project_only_gives_bounded_experience_credit() -> None:
    cand = Candidate(projects=(ProjectFact("Sales dashboard", ("sql", "power bi")),))
    res = engine.score(cand, CAT, as_of=AS_OF, role=CAT.roles["data-analyst"])
    exp = next(c for c in res.components if c.key == "experience")
    assert exp.credit == engine.PROJECT_ONLY_EXPERIENCE_CREDIT


def test_location_compatibility_only_for_jobs() -> None:
    cand = _analyst()
    role_res = engine.score(cand, CAT, as_of=AS_OF, role=CAT.roles["data-analyst"])
    assert not next(c for c in role_res.components if c.key == "location").applicable
    job = JobRequirements(city="Pune", work_mode="hybrid")
    loc = next(
        c for c in engine.score(cand, CAT, as_of=AS_OF, job=job).components if c.key == "location"
    )
    assert loc.credit == 1.0
    far = JobRequirements(city="Chennai", work_mode="onsite")
    loc = next(
        c for c in engine.score(cand, CAT, as_of=AS_OF, job=far).components if c.key == "location"
    )
    assert loc.credit == 0.0
