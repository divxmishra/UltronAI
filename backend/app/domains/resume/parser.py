"""Rule-based resume extraction (``rules-v1``). No LLM, no network.

It produces *proposals* only, each with a confidence, the source lines and the fields it is
unsure about. It never assigns a skill level (a resume mention isn't proficiency evidence),
never converts grades, and never invents missing values. An approved LLM extractor can be
added later behind the same output contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.domains.career.catalog import load

EXTRACTOR = "rules-v1"

SECTION_ALIASES = {
    "education": r"education|academic (details|background|qualifications?)|qualifications?"
    r"|academics",
    "skills": r"(technical |key |core )?skills|technologies|tools( and technologies)?"
    r"|competencies|tech stack",
    "experience": r"(work |professional )?experience|employment( history)?|internships?"
    r"|work history",
    "projects": r"(academic |personal |key )?projects",
    "certifications": r"certifications?|certificates?|courses|licenses?( and certifications)?",
    "other": r"summary|objective|profile|about me|achievements|awards|hobbies|interests|languages|"
    r"declaration|personal (details|information)|extra[- ]curricular( activities)?|references|"
    r"positions? of responsibility|activities",
}
_HEADING = re.compile(
    r"^\s*(?:#+\s*)?("
    + "|".join(f"(?P<{k}>{v})" for k, v in SECTION_ALIASES.items())
    + r")\s*:?\s*$",
    re.I,
)

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
_RANGE = re.compile(
    rf"(?P<start>{_DATE})\s*(?:-|\u2013|\u2014|to)\s*"
    rf"(?P<end>{_DATE}|present|current|now|ongoing|till date)",
    re.I,
)
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}

DEGREES: list[tuple[str, str]] = [
    (r"\bph\.?\s?d\b|\bdoctorate\b", "doctorate"),
    (
        r"\bm\.?\s?tech\b|\bm\.?\s?e\.?\b(?!\w)|\bmba\b|\bm\.?\s?sc\b|\bmca\b|\bm\.?\s?com\b|\bm\.?\s?a\.?\b(?=\s|$|,)|\bmaster'?s?\b|\bpgdm\b|\bpost\s?graduat",
        "postgraduate",
    ),
    (
        r"\bb\.?\s?tech\b|\bb\.?\s?e\.?\b(?=\s|$|,|\()|\bb\.?\s?sc\b|\bbca\b|\bb\.?\s?com\b|\bbba\b|\bb\.?\s?a\.?\b(?=\s|$|,|\()|\bbachelor'?s?\b|\bundergraduat|\bllb\b|\bmbbs\b|\bb\.?\s?pharm",
        "undergraduate",
    ),
    (r"\bdiploma\b|\bpolytechnic\b", "diploma"),
    (
        r"\bclass\s?(xii|12)(th)?\b|\b12th\b|\bhsc\b|\bhigher secondary\b|\bintermediate\b"
        r"|\bsenior secondary\b|\bisc\b",
        "higher_secondary",
    ),
    (
        r"\bclass\s?(x|10)(th)?\b|\b10th\b|\bssc\b|\bsecondary school\b|\bmatriculation\b|\bicse\b",
        "secondary",
    ),
]
_INSTITUTION = re.compile(
    r"\b(university|college|institute|iit|nit|iiit|school|vidyalaya|academy|polytechnic)\b", re.I
)
_CGPA = re.compile(
    r"\b(?:c?gpa|cpi|sgpa)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*(10|4)(?:\.0)?)?", re.I
)
_PERCENT = re.compile(r"\b(\d{2}(?:\.\d{1,2})?)\s*%")
_BULLET = re.compile(r"^\s*(?:[-•*▪●◦·]|\d+[.)])\s*")


_PASSIVE_EXCLUDE = {
    "communication",
    "sales",
    "customer service",
    "accounting",
    "recruitment",
    "statistics",
    "networking",
    "content writing",
    "digital marketing",
    "user research",
    "wireframing",
    "manual testing",
}


@dataclass
class Proposal:
    kind: str
    values: dict[str, Any]
    confidence: float
    excerpt: str
    uncertain: list[str] = field(default_factory=list)


def _norm_year(y: str) -> int | None:
    y = y.strip("'")
    if len(y) == 2:
        return 2000 + int(y) if int(y) < 50 else 1900 + int(y)
    return int(y) if len(y) == 4 else None


def _to_month(token: str) -> str | None:
    t = token.strip().lower()
    m = re.match(rf"({_MONTH})\s*'?(\d{{2,4}})", t)
    if m:
        month = _MONTHS.get(m.group(1)[:3])
        year = _norm_year(m.group(2))
        return f"{year:04d}-{month:02d}" if month and year else None
    m = re.match(r"(\d{1,2})/(\d{4})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return f"{int(m.group(2)):04d}-{int(m.group(1)):02d}"
    return None  # a bare year has no month: we don't invent one


def sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"header": []}
    current = "header"
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = _HEADING.match(line) if len(line) < 60 else None
        if m:
            current = next(k for k in SECTION_ALIASES if m.group(k))
            out.setdefault(current, [])
            continue
        out.setdefault(current, []).append(line)
    return out


def _skills(secs: dict[str, list[str]]) -> list[Proposal]:
    cat = load()
    # Passive scan (outside a Skills section): canonical technical names only. Aliases such as
    # "spring", "node" or "ts" and soft skills are too ambiguous in free text.
    vocab = sorted(
        {v for v in cat.canonical.values() if len(v) >= 3 and v not in _PASSIVE_EXCLUDE},
        key=len,
        reverse=True,
    )
    found: dict[str, Proposal] = {}
    listed = secs.get("skills", [])
    for line in listed:
        body = re.sub(r"^[^:]{1,40}:\s*", "", _BULLET.sub("", line))  # "Languages: a, b"
        for part in re.split(r"[,|;/•·]| and ", body):
            name = part.strip(" .-\u2013\u2014()")
            if 1 < len(name) <= 40 and len(name.split()) <= 4:
                key = cat.canonical_skill(name)
                found.setdefault(key, Proposal("skills", {"name": name}, 0.8, line[:300]))
    whole = "\n".join(line for k, v in secs.items() if k != "skills" for line in v)
    lowered = whole.lower()
    for term in vocab:
        if term in found:
            continue
        m = re.search(rf"(?<![\w+#]){re.escape(term)}(?![\w+#])", lowered)
        if m:
            start = lowered.rfind("\n", 0, m.start()) + 1
            end = lowered.find("\n", m.end())
            excerpt = whole[start : end if end != -1 else None][:300]
            # Mentioned in passing only: lower confidence.
            found.setdefault(term, Proposal("skills", {"name": term}, 0.5, excerpt))
    return list(found.values())


def _education(secs: dict[str, list[str]]) -> list[Proposal]:
    lines = secs.get("education", [])
    out: list[Proposal] = []
    for i, line in enumerate(lines):
        level = next((lv for pat, lv in DEGREES if re.search(pat, line, re.I)), None)
        if level is None:
            continue
        window = lines[i : i + 3]
        joined = " ".join(window)
        qual = _BULLET.sub("", line).split(",")[0].split("|")[0].strip()[:160]
        qual = (
            re.sub(r"\s*[\(\[]?\s*(\d{4}|" + _MONTH + r").*$", "", qual, flags=re.I).strip() or qual
        )
        values: dict[str, Any] = {"qualification": qual, "level": level}
        uncertain = ["status"]
        inst = next((w for w in window if _INSTITUTION.search(w)), None)
        if inst:
            values["institution"] = _BULLET.sub("", inst).split("|")[0].strip()[:200]
        rng = _RANGE.search(joined)
        status = "completed"
        if rng:
            values["start_month"] = _to_month(rng.group("start"))
            end = rng.group("end").lower()
            if end in ("present", "current", "now", "ongoing", "till date"):
                status = "pursuing"
            else:
                values["end_month"] = _to_month(end)
        elif re.search(r"\b(pursuing|expected|ongoing|present)\b", joined, re.I):
            status = "pursuing"
        values["status"] = status
        g = _CGPA.search(joined)
        p = _PERCENT.search(joined)
        if g:
            values["score"] = g.group(1)
            values["grading_system"] = "cgpa_4" if g.group(2) == "4" else "cgpa_10"
            if not g.group(2):
                uncertain.append("grading_system")
        elif p:
            values["score"] = p.group(1)
            values["grading_system"] = "percentage"
        values = {k: v for k, v in values.items() if v is not None}
        if "institution" not in values:
            uncertain.append("institution")
        out.append(Proposal("education", values, 0.6, "\n".join(window)[:600], uncertain))
    return out


def _experience(secs: dict[str, list[str]]) -> list[Proposal]:
    lines = secs.get("experience", [])
    out: list[Proposal] = []
    for i, line in enumerate(lines):
        rng = _RANGE.search(line)
        if not rng:
            continue
        before = line[: rng.start()].strip(" |,-\u2013\u2014(")
        title_line = before or (lines[i - 1] if i > 0 else "")
        title_line = _BULLET.sub("", title_line)
        pieces = re.split(r"\s+(?:at|@)\s+|\s*[|,\u2013\u2014-]\s+", title_line)
        parts = [p.strip() for p in pieces if p.strip()]
        if not parts:
            continue
        title = parts[0][:160]
        org = parts[1][:200] if len(parts) > 1 else None
        end = rng.group("end").lower()
        current = end in ("present", "current", "now", "ongoing", "till date")
        desc_lines = []
        for nxt in lines[i + 1 : i + 8]:
            if _RANGE.search(nxt):
                break
            desc_lines.append(_BULLET.sub("", nxt))
        text_all = f"{title_line} {' '.join(desc_lines)}".lower()
        kind = (
            "internship" if re.search(r"\bintern(ship)?\b|\btrainee\b", text_all) else "employment"
        )
        values: dict[str, Any] = {
            "kind": kind,
            "title": title,
            "organization": org,
            "start_month": _to_month(rng.group("start")),
            "end_month": None if current else _to_month(end),
            "is_current": current,
            "description": "\n".join(desc_lines)[:4000] or None,
        }
        uncertain = ["kind"]
        if org is None:
            uncertain.append("organization")
        if values["start_month"] is None:
            uncertain.append("start_month")
        if not current and values["end_month"] is None:
            uncertain.append("end_month")
        values = {k: v for k, v in values.items() if v is not None}
        out.append(
            Proposal("experience", values, 0.55, "\n".join([line, *desc_lines])[:600], uncertain)
        )
    return out


def _projects(secs: dict[str, list[str]]) -> list[Proposal]:
    lines = secs.get("projects", [])
    out: list[Proposal] = []
    current: dict[str, Any] | None = None
    for line in lines:
        is_bullet = bool(_BULLET.match(line))
        if not is_bullet and len(line) <= 90 and not line.endswith("."):
            if current:
                out.append(_project(current))
            name = re.split(r"\s*[|\u2013\u2014:]\s*|\s+-\s+", line)[0].strip()[:160]
            current = {"name": name, "lines": [line]}
        elif current:
            current["lines"].append(_BULLET.sub("", line))
    if current:
        out.append(_project(current))
    return out


def _project(cur: dict[str, Any]) -> Proposal:
    desc = "\n".join(cur["lines"][1:])[:4000] or None
    values = {k: v for k, v in {"name": cur["name"], "description": desc}.items() if v}
    url = re.search(r"https?://\S+", "\n".join(cur["lines"]))
    if url:
        values["url"] = url.group(0).rstrip(").,")[:500]
    return Proposal("projects", values, 0.5, "\n".join(cur["lines"])[:600], ["skills_used"])


def _certifications(secs: dict[str, list[str]]) -> list[Proposal]:
    out = []
    for line in secs.get("certifications", []):
        name = _BULLET.sub("", line).strip()
        if 3 <= len(name) <= 200:
            pieces = re.split(r"\s*[|\u2013\u2014]\s*|\s+-\s+|,\s*(?=[A-Z])", name)
            parts = [p.strip() for p in pieces if p.strip()]
            values = {"name": parts[0][:200]}
            if len(parts) > 1 and not re.fullmatch(r"\d{4}", parts[1]):
                values["issuer"] = parts[1][:200]
            out.append(Proposal("certifications", values, 0.5, line[:300], ["issuer"]))
    return out


def parse(text: str) -> list[Proposal]:
    secs = sections(text)
    return [
        *_education(secs),
        *_skills(secs),
        *_experience(secs),
        *_projects(secs),
        *_certifications(secs),
    ]
