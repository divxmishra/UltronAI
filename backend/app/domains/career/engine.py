"""Deterministic eligibility and weighted match engines (CLAUDE.md §7).

Pure functions over plain data: no database, no clock, no LLM. The same inputs and the
same formula version always produce the same result. ``as_of`` (YYYY-MM) is an explicit
input so "current" roles are counted reproducibly.

Layers:
1. Eligibility: hard requirements only. Each check is eligible / ineligible / unknown.
   Unknown stays unknown. A hard mismatch can never be offset by the score.
2. Weighted score 0-100: visible, versioned weights per role. Only confirmed facts count.
3. Explanations are produced by the career-intelligence layer, not here.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Literal

from app.domains.career.catalog import Catalogue, Role

FORMULA_VERSION = "match-v1"

# Credit for a requirement satisfied only by a *related* (not equivalent) skill.
RELATED_CREDIT = 0.25
# Months of relevant professional experience that earn full experience credit in role mode.
ROLE_MODE_FULL_EXPERIENCE_MONTHS = 12
INTERNSHIP_FACTOR = 0.5  # internship months count half towards professional experience
PROJECT_ONLY_EXPERIENCE_CREDIT = 0.25

Check = Literal["eligible", "ineligible", "unknown"]

LEVEL_ORDER = {
    "none": 0,
    "secondary": 1,
    "higher_secondary": 2,
    "certificate": 2,
    "diploma": 3,
    "undergraduate": 4,
    "postgraduate": 5,
    "doctorate": 6,
}


# --- inputs ------------------------------------------------------------------------------


@dataclass(frozen=True)
class SkillFact:
    name: str
    level: str | None = None


@dataclass(frozen=True)
class ExperienceFact:
    kind: str  # employment | internship | academic | personal
    title: str
    start_month: str | None
    end_month: str | None
    is_current: bool = False
    skills_used: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProjectFact:
    name: str
    skills_used: tuple[str, ...] = ()
    experience_linked: bool = False


@dataclass(frozen=True)
class EducationFact:
    level: str | None
    field_of_study: str | None
    status: str
    active_backlogs: int | None = None


@dataclass(frozen=True)
class Preferences:
    work_modes: tuple[str, ...] = ()
    target_cities: tuple[str, ...] = ()
    open_to_relocation: bool | None = None
    job_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class Candidate:
    """Only confirmed facts are passed in. Proposals never reach the engine."""

    skills: tuple[SkillFact, ...] = ()
    experience: tuple[ExperienceFact, ...] = ()
    projects: tuple[ProjectFact, ...] = ()
    education: tuple[EducationFact, ...] = ()
    preferences: Preferences = field(default_factory=Preferences)


@dataclass(frozen=True)
class JobRequirements:
    """Hard requirements stated by a job listing. None = not stated."""

    min_experience_months: int | None = None
    education_levels_any: tuple[str, ...] = ()
    accepts_pursuing: bool | None = None
    allows_active_backlogs: bool | None = None
    work_mode: str | None = None  # remote | hybrid | onsite
    city: str | None = None
    job_type: str | None = None
    required: tuple[tuple[str, ...], ...] = ()
    preferred: tuple[tuple[str, ...], ...] = ()


# --- outputs -----------------------------------------------------------------------------


@dataclass
class EligibilityCheck:
    key: str
    status: Check
    evidence: str


@dataclass
class Eligibility:
    status: Check
    checks: list[EligibilityCheck]


@dataclass
class Component:
    key: str
    weight: int
    applicable: bool
    credit: float  # 0..1
    explanation: str


@dataclass
class SkillMatch:
    requirement: list[str]
    status: Literal["matched", "transferable", "missing"]
    via: str | None  # the user's skill that satisfied it


@dataclass
class MatchResult:
    score: int
    formula_version: str
    catalogue_version: str
    weights: dict[str, int]
    components: list[Component]
    required: list[SkillMatch]
    preferred: list[SkillMatch]
    eligibility: Eligibility | None  # None in role mode: no hard requirements exist
    inputs_hash: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


# --- helpers -----------------------------------------------------------------------------


def _month_index(m: str) -> int:
    y, mo = m.split("-")
    return int(y) * 12 + int(mo) - 1


def months_by_kind(experience: tuple[ExperienceFact, ...], as_of: str) -> dict[str, int]:
    """Distinct calendar months per kind. Overlapping entries are never double-counted."""
    seen: dict[str, set[int]] = {}
    limit = _month_index(as_of)
    for e in experience:
        if not e.start_month:
            continue
        start = _month_index(e.start_month)
        if e.is_current:
            end = limit
        elif e.end_month:
            end = _month_index(e.end_month)
        else:
            continue  # ended at an unknown time: not counted, reported as unknown
        end = min(end, limit)
        if end < start:
            continue
        seen.setdefault(e.kind, set()).update(range(start, end + 1))
    # Internship months that overlap employment months are not counted twice.
    if "internship" in seen and "employment" in seen:
        seen["internship"] -= seen["employment"]
    return {k: len(v) for k, v in seen.items()}


def _undated(experience: tuple[ExperienceFact, ...], kinds: set[str]) -> int:
    return sum(
        1
        for e in experience
        if e.kind in kinds and (not e.start_month or (not e.end_month and not e.is_current))
    )


def candidate_skills(c: Candidate, cat: Catalogue) -> dict[str, str]:
    """Canonical skill → where it came from (first source wins, skills list first)."""
    out: dict[str, str] = {}
    for s in c.skills:
        out.setdefault(cat.canonical_skill(s.name), f"skill: {s.name}")
    for e in c.experience:
        for name in e.skills_used:
            out.setdefault(cat.canonical_skill(name), f"used in {e.title}")
    for p in c.projects:
        for name in p.skills_used:
            out.setdefault(cat.canonical_skill(name), f"project: {p.name}")
    return out


def _match_groups(
    groups: tuple[tuple[str, ...], ...], have: dict[str, str], cat: Catalogue
) -> tuple[list[SkillMatch], float]:
    results: list[SkillMatch] = []
    total = 0.0
    for group in groups:
        need = [cat.canonical_skill(s) for s in group]
        exact = next((n for n in need if n in have), None)
        if exact is not None:
            results.append(SkillMatch(list(group), "matched", have[exact]))
            total += 1.0
            continue
        related = next(
            (
                (h, src)
                for n in need
                for h, src in sorted(have.items())
                if cat.relation(h, n) == "related"
            ),
            None,
        )
        if related is not None:
            results.append(SkillMatch(list(group), "transferable", f"{related[1]} (related)"))
            total += RELATED_CREDIT
        else:
            results.append(SkillMatch(list(group), "missing", None))
    credit = total / len(groups) if groups else 1.0
    return results, credit


def inputs_hash(*parts: object) -> str:
    blob = json.dumps(
        [asdict(p) if hasattr(p, "__dataclass_fields__") else p for p in parts],  # type: ignore[call-overload]
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


# --- eligibility -------------------------------------------------------------------------


def evaluate_eligibility(c: Candidate, req: JobRequirements, as_of: str) -> Eligibility:
    checks: list[EligibilityCheck] = []

    if req.min_experience_months is not None and req.min_experience_months > 0:
        months = months_by_kind(c.experience, as_of).get("employment", 0)
        undated = _undated(c.experience, {"employment"})
        need = req.min_experience_months
        if months >= need:
            checks.append(
                EligibilityCheck(
                    "experience", "eligible", f"{months} months of employment; {need} required."
                )
            )
        elif undated:
            checks.append(
                EligibilityCheck(
                    "experience",
                    "unknown",
                    f"{months} dated months; {undated} entr{'y' if undated == 1 else 'ies'} "
                    f"without full dates. {need} required.",
                )
            )
        else:
            checks.append(
                EligibilityCheck(
                    "experience",
                    "ineligible",
                    f"{months} months of employment; {need} required.",
                )
            )

    if req.education_levels_any:
        need_rank = min(LEVEL_ORDER.get(lv, 99) for lv in req.education_levels_any)
        ok_status = {"completed", "awaiting_results"}
        if req.accepts_pursuing:
            ok_status.add("pursuing")
        if not c.education:
            checks.append(EligibilityCheck("education", "unknown", "No education added yet."))
        else:
            meets = [
                e
                for e in c.education
                if e.level and LEVEL_ORDER.get(e.level, -1) >= need_rank and e.status in ok_status
            ]
            unlevelled = [e for e in c.education if not e.level]
            pursuing_only = [
                e
                for e in c.education
                if e.level
                and LEVEL_ORDER.get(e.level, -1) >= need_rank
                and e.status == "pursuing"
                and req.accepts_pursuing is None
            ]
            wanted = " or ".join(req.education_levels_any)
            if meets:
                checks.append(
                    EligibilityCheck("education", "eligible", f"Has {meets[0].level} ({wanted}).")
                )
            elif unlevelled or pursuing_only:
                checks.append(
                    EligibilityCheck(
                        "education",
                        "unknown",
                        f"Needs {wanted}; level or completion not clear from your profile.",
                    )
                )
            else:
                checks.append(
                    EligibilityCheck("education", "ineligible", f"Needs {wanted} (completed).")
                )

    if req.allows_active_backlogs is False:
        counts = [e.active_backlogs for e in c.education if e.status != "no_formal_qualification"]
        if any(n and n > 0 for n in counts):
            checks.append(
                EligibilityCheck("backlogs", "ineligible", "Listing requires no active backlogs.")
            )
        elif counts and all(n == 0 for n in counts):
            checks.append(EligibilityCheck("backlogs", "eligible", "No active backlogs."))
        else:
            checks.append(
                EligibilityCheck("backlogs", "unknown", "Backlog status not in your profile.")
            )

    statuses = {ch.status for ch in checks}
    overall: Check = (
        "ineligible"
        if "ineligible" in statuses
        else "unknown"
        if "unknown" in statuses
        else "eligible"
    )
    return Eligibility(overall, checks)


# --- scoring -----------------------------------------------------------------------------


def _experience_component(
    c: Candidate, cat: Catalogue, role: Role | None, req: JobRequirements | None, as_of: str, w: int
) -> Component:
    months = months_by_kind(c.experience, as_of)
    emp = months.get("employment", 0)
    if req is not None and req.min_experience_months is not None:
        need = req.min_experience_months
        if need == 0:
            return Component("experience", w, True, 1.0, "No experience required.")
        credit = min(1.0, emp / need)
        return Component(
            "experience", w, True, credit, f"{emp} of {need} required months of employment."
        )
    # Role mode: relevance = experience whose skills overlap the role's skills.
    role_skills = {
        cat.canonical_skill(s) for g in (role.required + role.preferred if role else ()) for s in g
    }
    relevant = tuple(
        e
        for e in c.experience
        if e.kind in ("employment", "internship")
        and (not role_skills or {cat.canonical_skill(s) for s in e.skills_used} & role_skills)
    )
    rel_months = months_by_kind(relevant, as_of)
    weighted = rel_months.get("employment", 0) + INTERNSHIP_FACTOR * rel_months.get("internship", 0)
    credit = min(1.0, weighted / ROLE_MODE_FULL_EXPERIENCE_MONTHS)
    expl = (
        f"{rel_months.get('employment', 0)} months relevant employment, "
        f"{rel_months.get('internship', 0)} months relevant internship "
        f"(internships count half; full credit at {ROLE_MODE_FULL_EXPERIENCE_MONTHS} months)."
    )
    if credit < PROJECT_ONLY_EXPERIENCE_CREDIT:
        proj = [
            p
            for p in c.projects
            if not p.experience_linked
            and {cat.canonical_skill(s) for s in p.skills_used} & role_skills
        ]
        if proj:
            credit = PROJECT_ONLY_EXPERIENCE_CREDIT
            expl += f" {len(proj)} relevant project(s) give partial credit."
    return Component("experience", w, True, round(credit, 4), expl)


def _education_component(c: Candidate, role: Role | None, w: int) -> Component:
    fields = role.fields_of_study if role else ()
    if not fields:
        return Component("education", w, False, 0.0, "No field of study expected for this role.")
    if not c.education:
        return Component("education", w, True, 0.5, "No education added; treated as unknown.")
    named = [e.field_of_study.lower() for e in c.education if e.field_of_study]
    if any(f in n or n in f for n in named for f in fields):
        return Component("education", w, True, 1.0, "Field of study is relevant to this role.")
    if not named:
        return Component("education", w, True, 0.5, "Field of study not stated; unknown.")
    return Component("education", w, True, 0.0, "Field of study isn't one typically asked for.")


def _location_component(c: Candidate, req: JobRequirements | None, w: int) -> Component:
    if req is None or (req.work_mode is None and req.city is None):
        return Component("location", w, False, 0.0, "Not applicable.")
    p = c.preferences
    if req.work_mode == "remote":
        ok = not p.work_modes or "remote" in p.work_modes
        return Component(
            "location",
            w,
            True,
            1.0 if ok else 0.0,
            "Remote role." + ("" if ok else " Not your preference."),
        )
    city_ok = (
        req.city is not None and any(req.city.lower() == t.lower() for t in p.target_cities)
    ) or bool(p.open_to_relocation)
    mode_ok = not p.work_modes or (req.work_mode in p.work_modes if req.work_mode else True)
    if not p.target_cities and p.open_to_relocation is None:
        return Component("location", w, True, 0.5, "Your location preferences aren't set.")
    credit = (0.5 if city_ok else 0.0) + (0.5 if mode_ok else 0.0)
    return Component(
        "location",
        w,
        True,
        credit,
        f"City {'matches' if city_ok else 'is not in'} your preferences; "
        f"work mode {'matches' if mode_ok else 'differs'}.",
    )


def score(
    c: Candidate,
    cat: Catalogue,
    *,
    as_of: str,
    role: Role | None = None,
    job: JobRequirements | None = None,
) -> MatchResult:
    if role is None and job is None:
        raise ValueError("score() needs a role or a job")
    weights = cat.weights_for(role) if role else dict(cat.default_weights)
    have = candidate_skills(c, cat)
    req_groups = job.required if job and job.required else (role.required if role else ())
    pref_groups = job.preferred if job and job.preferred else (role.preferred if role else ())
    required, req_credit = _match_groups(req_groups, have, cat)
    preferred, pref_credit = _match_groups(pref_groups, have, cat)
    n_req = sum(1 for m in required if m.status == "matched")
    n_pref = sum(1 for m in preferred if m.status == "matched")
    components = [
        Component(
            "required_skills",
            weights["required_skills"],
            bool(req_groups),
            round(req_credit, 4),
            f"{n_req} of {len(req_groups)} required skills matched"
            f" (related skills earn {RELATED_CREDIT:g}).",
        ),
        Component(
            "preferred_skills",
            weights["preferred_skills"],
            bool(pref_groups),
            round(pref_credit, 4),
            f"{n_pref} of {len(pref_groups)} preferred skills matched.",
        ),
        _experience_component(c, cat, role, job, as_of, weights["experience"]),
        _education_component(c, role, weights["education"]),
        _location_component(c, job, weights["location"]),
    ]
    applicable = [x for x in components if x.applicable]
    total_w = sum(x.weight for x in applicable)
    raw = sum(x.weight * x.credit for x in applicable) / total_w * 100 if total_w else 0.0
    # Round half up, deterministically.
    value = int(raw + 0.5 + 1e-9)
    eligibility = evaluate_eligibility(c, job, as_of) if job is not None else None
    return MatchResult(
        score=max(0, min(100, value)),
        formula_version=FORMULA_VERSION,
        catalogue_version=cat.version,
        weights=weights,
        components=components,
        required=required,
        preferred=preferred,
        eligibility=eligibility,
        inputs_hash=inputs_hash(
            c, job, role.slug if role else None, as_of, FORMULA_VERSION, cat.version
        ),
    )
