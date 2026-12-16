"""Communication practice: prompt bank, attempts and deterministic feedback (CLAUDE.md §9)."""

from __future__ import annotations

import json
import uuid
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.domains.coaching import metrics
from app.domains.coaching.models import PracticeAttempt

DATA = Path(__file__).parent / "data" / "prompts_v1.json"
HISTORY_LIMIT = 50
MAX_ATTEMPTS_PER_USER = 500  # oldest are trimmed; keeps storage bounded


@cache
def bank() -> dict[str, Any]:
    raw: dict[str, Any] = json.loads(DATA.read_text(encoding="utf-8"))
    return raw


def modes_out() -> dict[str, Any]:
    b = bank()
    return {
        "version": b["version"],
        "status": b["status"],
        "metrics_version": metrics.VERSION,
        "not_assessed": ["grammar", "vocabulary", "relevance"],
        "modes": [
            {
                "id": mid,
                "label": cfg["label"],
                "goal": cfg["goal"],
                "prompts": [
                    {"id": p["id"], "language": p["language"], "text": p["text"]}
                    for p in cfg["prompts"]
                ],
            }
            for mid, cfg in b["modes"].items()
        ],
    }


def _prompt(mode: str, prompt_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    cfg = bank()["modes"].get(mode)
    if cfg is None:
        raise AppError(422, "validation_error", "Unknown practice mode.")
    for p in cfg["prompts"]:
        if p["id"] == prompt_id:
            return cfg, p
    raise AppError(422, "validation_error", "Unknown prompt for this mode.")


def attempt_out(a: PracticeAttempt) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "mode": a.mode,
        "prompt_id": a.prompt_id,
        "language": a.language,
        "input_mode": a.input_mode,
        "stt_confidence": a.stt_confidence,
        "duration_seconds": a.duration_seconds,
        "text": a.text,
        "metrics": a.metrics,
        "created_at": a.created_at.isoformat(),
    }


def create_attempt(
    db: Session,
    user_id: uuid.UUID,
    *,
    mode: str,
    prompt_id: str,
    text: str,
    input_mode: str,
    stt_confidence: float | None,
    duration_seconds: float | None,
) -> dict[str, Any]:
    text = text.strip()
    if not text:
        raise AppError(422, "validation_error", "Say or type something first.")
    cfg, prompt = _prompt(mode, prompt_id)
    voice = input_mode == "voice"
    m = metrics.assess(
        mode,
        prompt,
        text,
        input_mode=input_mode,
        duration_seconds=duration_seconds if voice else None,
        mode_cfg=cfg,
    )
    if voice and stt_confidence is not None and stt_confidence < 0.6:
        m["notes"] = [
            "Speech recognition was unsure about parts of this. The text you submitted was "
            "measured; recognition quality never counts against you."
        ]
    a = PracticeAttempt(
        user_id=user_id,
        mode=mode,
        prompt_id=prompt_id,
        language=prompt["language"],
        input_mode=input_mode,
        stt_confidence=stt_confidence if voice else None,
        duration_seconds=duration_seconds if voice else None,
        text=text,
        metrics_version=metrics.VERSION,
        metrics=m,
    )
    db.add(a)
    db.flush()
    _trim(db, user_id)
    db.commit()
    return attempt_out(a)


def _trim(db: Session, user_id: uuid.UUID) -> None:
    keep = (
        select(PracticeAttempt.id)
        .where(PracticeAttempt.user_id == user_id)
        .order_by(PracticeAttempt.created_at.desc())
        .limit(MAX_ATTEMPTS_PER_USER)
    )
    db.execute(
        delete(PracticeAttempt).where(
            PracticeAttempt.user_id == user_id, PracticeAttempt.id.not_in(keep)
        )
    )


def history(db: Session, user_id: uuid.UUID, mode: str | None) -> list[dict[str, Any]]:
    q = select(PracticeAttempt).where(PracticeAttempt.user_id == user_id)
    if mode:
        q = q.where(PracticeAttempt.mode == mode)
    rows = db.scalars(q.order_by(PracticeAttempt.created_at.desc()).limit(HISTORY_LIMIT))
    return [attempt_out(a) for a in rows]


def delete_attempt(db: Session, user_id: uuid.UUID, attempt_id: uuid.UUID) -> None:
    a = db.get(PracticeAttempt, attempt_id)
    if a is None or a.user_id != user_id:
        raise AppError(404, "not_found", "That practice attempt wasn't found.")
    db.delete(a)
    db.commit()
