"""Deterministic communication metrics for practice attempts (`comm-v1`, CLAUDE.md §9).

Only observable features of the submitted text (and, for voice, the speaking time measured by
the browser) are measured. Nothing here judges accent, personality, confidence or honesty, and
Hindi-English code-switching is never penalised. Grammar, vocabulary and relevance need an
approved language model, so they are reported as "not assessed" rather than guessed.

Pace uses a broad reference range for explanatory speech, not a per-language calibration; the
report says so.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from app.domains.interview.evaluate import communication, key_point_hits, structure

VERSION = "comm-v1"

# Broad reference range for clear explanatory speech (words per minute). Not calibrated per
# language; shown as guidance, never as a score.
PACE_RANGE = (110, 170)
MIN_PACE_SECONDS = 5.0
LONG_SENTENCE = 30

_WORD = re.compile(r"\w+", re.UNICODE)
_PROJECT_CUES = {
    "problem": re.compile(r"\b(problem|issue|needed|wanted|goal|challenge|pain)\b", re.I),
    "role": re.compile(r"\b(i|my role|i was|i led|i built|i designed|i wrote)\b", re.I),
    "approach": re.compile(
        r"\b(used|built|designed|chose|implemented|because|architecture|stack|approach)\b", re.I
    ),
    "result": re.compile(
        r"\b(result|outcome|improv|reduc|increas|saved|users|launched|learn|\d+\s?%)", re.I
    ),
}
_EXAMPLE = re.compile(
    r"\b(for example|for instance|e\.g\.|like when|imagine|such as|jaise)\b", re.I
)
_REASON = re.compile(r"\b(because|so that|which means|therefore|that's why|isliye|kyunki)\b", re.I)


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def read_aloud_match(passage: str, spoken: str) -> dict[str, Any]:
    """How much of the passage appears, in order, in what was said (word level)."""
    want, got = _words(passage), _words(spoken)
    if not want:
        return {"match_percent": 0, "missed_words": []}
    sm = difflib.SequenceMatcher(a=want, b=got, autojunk=False)
    matched = sum(b.size for b in sm.get_matching_blocks())
    missed: list[str] = []
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        if tag in ("delete", "replace"):
            missed.extend(want[i1:i2])
    return {"match_percent": round(matched * 100 / len(want)), "missed_words": missed[:12]}


def pace(words: int, seconds: float | None) -> dict[str, Any]:
    if seconds is None or seconds < MIN_PACE_SECONDS:
        return {"wpm": None, "band": "not_measured"}
    wpm = round(words * 60 / seconds)
    lo, hi = PACE_RANGE
    band = "slow" if wpm < lo else "fast" if wpm > hi else "steady"
    return {"wpm": wpm, "band": band}


def assess(
    mode: str,
    prompt: dict[str, Any],
    text: str,
    *,
    input_mode: str,
    duration_seconds: float | None,
    mode_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Return metrics, mode-specific checks and short improvement tips."""
    comm = communication(text)
    voice = input_mode == "voice"
    m: dict[str, Any] = {
        "version": VERSION,
        "communication": comm,
        "pace": pace(comm["words"], duration_seconds if voice else None),
        "not_assessed": ["grammar", "vocabulary", "relevance"],
        "checks": {},
        "tips": [],
    }
    tips: list[str] = m["tips"]
    checks: dict[str, Any] = m["checks"]

    if mode == "read_aloud":
        checks["read_aloud"] = read_aloud_match(prompt["text"], text)
        if checks["read_aloud"]["match_percent"] < 85:
            tips.append("Some words didn't come through. Slow down a little on the missed words.")
    elif mode == "concise":
        limit = int(mode_cfg.get("target_max_words", 60))
        checks["within_limit"] = comm["words"] <= limit
        checks["word_limit"] = limit
        if not checks["within_limit"]:
            tips.append(f"Try to land the answer in {limit} words: lead with the main point.")
    elif mode == "structured":
        checks["structure"] = structure(text)
        for part, label in (
            ("situation", "the situation"),
            ("action", "what you did"),
            ("result", "the result"),
        ):
            if not checks["structure"][part]:
                tips.append(f"Add {label}; it was hard to find in your answer.")
    elif mode == "spontaneous":
        need = float(mode_cfg.get("target_min_seconds", 45))
        if voice and duration_seconds is not None:
            checks["spoke_seconds"] = round(duration_seconds)
            checks["reached_target"] = duration_seconds >= need
            if not checks["reached_target"]:
                tips.append(
                    f"Keep going for about {int(need)} seconds; add an example or a reason."
                )
        else:
            checks["reached_target"] = None
    elif mode == "summarize":
        source_words = len(_words(prompt["text"]))
        ratio = round(comm["words"] * 100 / source_words) if source_words else 0
        hits = key_point_hits(text, prompt.get("key_points") or [])
        checks["length_percent_of_original"] = ratio
        checks["key_points"] = [
            {"point": p, "mentioned": h}
            for p, h in zip(prompt.get("key_points") or [], hits, strict=True)
        ]
        if ratio > 60:
            tips.append("A summary should be much shorter than the original: keep the main facts.")
        if hits and not all(hits):
            tips.append("Some main points from the passage are missing.")
    elif mode == "project":
        checks["project_parts"] = {k: bool(rx.search(text)) for k, rx in _PROJECT_CUES.items()}
        for part, ok in checks["project_parts"].items():
            if not ok:
                tips.append(f"Say more about the {part}.")
    elif mode == "technical":
        checks["has_example"] = bool(_EXAMPLE.search(text))
        checks["gives_reasons"] = bool(_REASON.search(text))
        hits = key_point_hits(text, prompt.get("key_points") or [])
        checks["key_points"] = [
            {"point": p, "mentioned": h}
            for p, h in zip(prompt.get("key_points") or [], hits, strict=True)
        ]
        if not checks["has_example"]:
            tips.append("Add a concrete example; it makes an explanation easier to follow.")
        if not checks["gives_reasons"]:
            tips.append('Explain why, not only what ("because…").')

    if comm["filler_rate_per_100"] > 6:
        tips.append("Fillers were frequent. A short silent pause works better than a filler.")
    if comm["avg_sentence_words"] > LONG_SENTENCE:
        tips.append("Sentences were long. Break ideas into shorter sentences.")
    if m["pace"]["band"] == "fast":
        tips.append("You spoke quickly. Slowing down slightly helps listeners follow.")
    elif m["pace"]["band"] == "slow":
        tips.append("Your pace was slow. Thinking pauses are fine; try to keep sentences flowing.")
    if not tips:
        tips.append("Clear on everything we measure. Try a harder prompt or another mode.")
    return m
