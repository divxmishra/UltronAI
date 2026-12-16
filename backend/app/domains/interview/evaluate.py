"""Interview evaluation.

``baseline-v1`` is deterministic and runs with no AI provider. It reports only what it can
measure honestly:

- key-point coverage: which listed key points the answer's words mention. This checks words,
  not understanding. It is computed for English answers only (the key points are English).
- communication signals: length, sentence length, filler words (English and Hindi/Hinglish
  fillers alike; code-switching itself is never penalised), structure cues for STAR answers.

Technical correctness, reasoning and completeness judgements are **not assessed** by the
baseline; the report says so. An approved LLM evaluator can fill them in later under its own
rubric version. Delivery and technical dimensions are always kept separate; skipped and
unanswered questions are never scored as wrong.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

EVALUATOR = "baseline-v1"
RUBRIC_VERSION = "rubric-2026.12-baseline.1"
KEY_POINT_MATCH = 0.6

_STOP = set(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "with",
        "is",
        "are",
        "be",
        "by",
        "as",
        "at",
        "it",
        "its",
        "this",
        "that",
        "from",
        "into",
        "than",
        "then",
        "your",
        "you",
        "yours",
        "what",
        "how",
        "why",
        "when",
        "which",
        "who",
        "whom",
        "do",
        "does",
        "did",
        "can",
        "could",
        "should",
        "would",
        "use",
        "used",
        "using",
        "not",
        "no",
    ]
)
_FILLERS_EN = (
    "um",
    "uh",
    "er",
    "erm",
    "you know",
    "basically",
    "actually",
    "literally",
    "i mean",
    "sort of",
    "kind of",
)
_FILLERS_HI = ("matlab", "yaani", "toh", "haan", "na", "accha", "bas")
_RESULT = re.compile(
    r"\b(result|outcome|led to|so that|improv|reduc|increas|saved|learn|"
    r"achiev|finally|in the end|\d+\s?%)",
    re.I,
)
_ACTION = re.compile(
    r"\b(i|we)\s+(\w+ed|built|wrote|made|led|took|did|chose|decided|asked|spoke|"
    r"created|set|ran|fixed|found|planned|used)\b",
    re.I,
)
_SITUATION = re.compile(r"\b(when|while|during|at my|in my|last year|once|there was)\b", re.I)


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in _STOP}


def key_point_hits(answer: str, key_points: tuple[str, ...] | list[str]) -> list[bool]:
    have = tokens(answer)
    hits = []
    for kp in key_points:
        need = tokens(kp)
        hits.append(bool(need) and len(need & have) / len(need) >= KEY_POINT_MATCH)
    return hits


def _count_phrase(text: str, phrase: str) -> int:
    return len(re.findall(rf"(?<![\w]){re.escape(phrase)}(?![\w])", text))


def communication(answer: str) -> dict[str, Any]:
    text = answer.strip()
    words = re.findall(r"\S+", text)
    sentences = [s for s in re.split(r"[.!?।]+", text) if s.strip()]
    low = text.lower()
    fillers = sum(_count_phrase(low, f) for f in (*_FILLERS_EN, *_FILLERS_HI))
    return {
        "words": len(words),
        "sentences": len(sentences),
        "avg_sentence_words": round(len(words) / len(sentences), 1) if sentences else 0,
        "filler_words": fillers,
        "filler_rate_per_100": round(fillers * 100 / len(words), 1) if words else 0,
    }


def structure(answer: str) -> dict[str, bool]:
    return {
        "situation": bool(_SITUATION.search(answer)),
        "action": bool(_ACTION.search(answer)),
        "result": bool(_RESULT.search(answer)),
    }


@dataclass
class TurnAssessment:
    index: int
    question: str
    type: str
    topic: str
    status: str  # answered | skipped | unanswered
    answer: str | None = None
    input_mode: str | None = None  # text | voice
    stt_confidence: float | None = None
    notes: list[str] = field(default_factory=list)
    followups: list[dict[str, str]] = field(default_factory=list)
    key_points: list[dict[str, Any]] = field(default_factory=list)
    coverage: float | None = None
    coverage_note: str | None = None
    communication: dict[str, Any] | None = None
    structure: dict[str, bool] | None = None
    technical_correctness: str = "not_assessed"
    actions: list[str] = field(default_factory=list)


def assess_turn(
    index: int,
    q_type: str,
    topic: str,
    question: str,
    key_points: list[str],
    answer: str | None,
    status: str,
    language: str,
    followups: list[dict[str, str]],
) -> TurnAssessment:
    ta = TurnAssessment(index, question, q_type, topic, status, answer=answer)
    ta.followups = followups
    if status != "answered" or not answer:
        ta.actions.append("Not answered. It isn't counted as wrong; practise it next time.")
        return ta
    full = " ".join([answer, *(f.get("answer") or "" for f in followups)])
    if key_points:
        if language == "en":
            hits = key_point_hits(full, key_points)
            ta.key_points = [
                {"point": kp, "mentioned": h} for kp, h in zip(key_points, hits, strict=True)
            ]
            ta.coverage = round(sum(hits) / len(hits), 2)
            missed = [kp for kp, h in zip(key_points, hits, strict=True) if not h]
            if missed:
                ta.actions.append("Consider covering: " + "; ".join(missed) + ".")
        else:
            ta.coverage_note = "Key-point coverage is only measured for English answers for now."
    ta.communication = communication(full)
    if ta.communication["words"] < 25:
        ta.actions.append("Your answer was short. Add a concrete detail or example.")
    if ta.communication["avg_sentence_words"] > 35:
        ta.actions.append("Some sentences are long. Shorter sentences are easier to follow.")
    if q_type in ("behavioral", "project"):
        ta.structure = structure(full)
        missing = [k for k, v in ta.structure.items() if not v]
        if missing:
            ta.actions.append("Structure: say more about the " + ", ".join(missing) + ".")
    return ta


def report(turns: list[TurnAssessment], meta: dict[str, Any]) -> dict[str, Any]:
    answered = [t for t in turns if t.status == "answered"]
    covs = [t.coverage for t in answered if t.coverage is not None]
    words = sum((t.communication or {}).get("words", 0) for t in answered)
    fillers = sum((t.communication or {}).get("filler_words", 0) for t in answered)
    coverage = round(sum(covs) / len(covs) * 100) if covs else None
    summary_bits = [f"You answered {len(answered)} of {len(turns)} questions."]
    if coverage is not None:
        summary_bits.append(f"Your answers mentioned {coverage}% of the key points we look for.")
    weakest = sorted(
        (t for t in answered if t.coverage is not None), key=lambda t: t.coverage or 0
    )[:2]
    if weakest and (weakest[0].coverage or 0) < 0.5:
        summary_bits.append(
            "Topics to revisit: " + ", ".join(sorted({t.topic for t in weakest})) + "."
        )
    return {
        "evaluator": EVALUATOR,
        "rubric_version": RUBRIC_VERSION,
        "summary": " ".join(summary_bits),
        "scores": {
            "overall": None,
            "technical_correctness": None,
            "key_point_coverage": coverage,
            "answered": len(answered),
            "total": len(turns),
        },
        "communication": {
            "words": words,
            "filler_rate_per_100": round(fillers * 100 / words, 1) if words else 0,
        },
        "limitations": [
            "Technical correctness, reasoning and an overall score need an AI evaluator. None has "
            "passed our privacy review yet, so they are not assessed.",
            "Key-point coverage checks whether words appear, not whether the answer is right.",
            "Unanswered and skipped questions are not counted as wrong.",
            *meta.get("limitations", []),
        ],
        "turns": [asdict(t) for t in turns],
        "conditions": meta.get("conditions", {}),
    }
