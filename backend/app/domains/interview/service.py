"""Interview Studio runtime: planning, the server-authoritative state machine, timing,
idempotent client events, rule-based follow-ups, adaptive difficulty and reports.

Rules enforced here (CLAUDE.md §9):

* Every state transition is validated against ``models.TRANSITIONS``.
* Every client event carries a ``client_event_id``; a duplicate returns the current state
  without being applied again.
* Paused and interrupted time is never charged to the time budget. An active session with no
  heartbeat for ``interview_interrupt_after_seconds`` becomes *interrupted* from the moment of
  the last activity, so a network outage costs nothing and is never scored.
* A pause never finalises an answer: the draft is kept and only an explicit submit answers.
* Strict mode gives no hints or feedback until the report. Follow-ups are neutral, generic
  prompts chosen by rules and capped by ``max_followups``.
* Skipped and unanswered questions are recorded as such, never as wrong.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.domains.career.catalog import load as load_catalogue
from app.domains.career.catalog import match_role
from app.domains.interview import bank, evaluate
from app.domains.interview.models import (
    OPEN_STATES,
    TRANSITIONS,
    InterviewEvent,
    InterviewReport,
    InterviewSession,
    InterviewTurn,
    ReportDispute,
    SessionState,
)
from app.domains.profile.models import CareerGoal, Project, ReviewState, Skill

log = get_logger(__name__)

MIN_ANSWER_WORDS = 3
LANGUAGES = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish"}
REMINDER = (
    "That answer looks very short. Please answer the question asked, or skip it if you prefer."
)


def now() -> datetime:
    return datetime.now(UTC)


def _words(text: str | None) -> int:
    return len((text or "").split())


# ── planning ──────────────────────────────────────────────────────────────────────────────


def create_session(db: Session, user_id: uuid.UUID, body: Any) -> InterviewSession:
    role_slug: str | None = None
    role_title = (body.role_title or "").strip()
    goal_id = None
    if body.goal_id:
        goal = db.get(CareerGoal, body.goal_id)
        if goal is None or goal.user_id != user_id:
            raise AppError(404, "not_found", "Goal not found.")
        goal_id, role_slug, role_title = goal.id, goal.role_slug, goal.target_role
    elif role_title:
        role = match_role(role_title)
        role_slug = role.slug if role else None
    else:
        raise AppError(422, "validation_error", "Choose a goal or type a target role.")

    skills = db.scalars(
        select(Skill.name).where(
            Skill.user_id == user_id, Skill.review_state == ReviewState.CONFIRMED
        )
    ).all()
    projects = db.scalars(
        select(Project.name)
        .where(Project.user_id == user_id, Project.review_state == ReviewState.CONFIRMED)
        .order_by(Project.created_at)
    ).all()
    sid = uuid.uuid4()
    p = bank.plan(
        seed=str(sid),
        kind=body.kind,
        duration=body.duration_minutes,
        difficulty=body.difficulty,
        role_slug=role_slug,
        user_skills=list(skills),
        projects=list(projects),
        topics=list(body.topics),
    )
    if not p["slots"]:
        raise AppError(422, "no_questions", "We couldn't build an interview from those settings.")
    if body.language != "en":
        p["limitations"].append(
            "Questions are in English for now. You can answer in Hindi or Hinglish; mixing "
            "languages is fine."
        )
    if role_slug is None:
        p["limitations"].append(
            "This role isn't in our catalogue yet, so technical questions use your own skills."
        )
    s = InterviewSession(
        id=sid,
        user_id=user_id,
        goal_id=goal_id,
        role_slug=role_slug,
        role_title=role_title[:160],
        kind=body.kind,
        difficulty=body.difficulty,
        duration_minutes=body.duration_minutes,
        language=body.language,
        mode=body.mode,
        strict=body.strict,
        max_followups=body.max_followups,
        topics=list(body.topics),
        state=SessionState.PLANNED,
        plan=p,
        last_activity_at=now(),
    )
    db.add(s)
    db.commit()
    return s


# ── loading and lazy timers ───────────────────────────────────────────────────────────────


def _get(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, *, lock: bool = False
) -> InterviewSession:
    q = select(InterviewSession).where(InterviewSession.id == session_id)
    if lock:
        q = q.with_for_update()
    s = db.scalars(q).first()
    if s is None or s.user_id != user_id:  # never reveal another user's session exists
        raise AppError(404, "not_found", "Interview not found.")
    return s


def _turns(db: Session, s: InterviewSession) -> list[InterviewTurn]:
    return list(
        db.scalars(
            select(InterviewTurn)
            .where(InterviewTurn.session_id == s.id)
            .order_by(InterviewTurn.index)
        ).all()
    )


def _current(db: Session, s: InterviewSession) -> InterviewTurn | None:
    return db.scalars(
        select(InterviewTurn).where(
            InterviewTurn.session_id == s.id, InterviewTurn.index == s.current_index
        )
    ).first()


def used_seconds(s: InterviewSession, at: datetime) -> float:
    """Active time charged to the budget. Paused/interrupted time is excluded."""
    if s.started_at is None:
        return 0.0
    suspended = s.state in (SessionState.PAUSED, SessionState.INTERRUPTED)
    end = s.ended_at or (s.paused_at if suspended else None) or at
    return max(0.0, (end - s.started_at).total_seconds() - s.paused_seconds)


def _record(
    db: Session, s: InterviewSession, kind: str, frm: str, client_event_id: str | None
) -> None:
    db.add(
        InterviewEvent(
            session_id=s.id,
            client_event_id=client_event_id or f"server:{uuid.uuid4()}",
            kind=kind,
            from_state=frm,
            to_state=s.state,
        )
    )


def _transition(s: InterviewSession, to: str) -> str:
    frm = s.state
    if to not in TRANSITIONS[frm]:
        raise AppError(409, "invalid_transition", f"This interview is {frm}; it can't be {to} now.")
    s.state = to
    s.version += 1
    return frm


def _suspend(db: Session, s: InterviewSession, to: str, at: datetime) -> str:
    frm = _transition(s, to)
    s.paused_at = at
    return frm


def _resume_clock(db: Session, s: InterviewSession, at: datetime) -> None:
    if s.paused_at is not None:
        gap = max(0.0, (at - s.paused_at).total_seconds())
        s.paused_seconds += gap
        turn = _current(db, s)
        if turn is not None and turn.status == "asked":
            turn.paused_seconds += gap
        s.paused_at = None


def tick(db: Session, s: InterviewSession, settings: Settings, at: datetime) -> bool:
    """Apply time-based transitions lazily. Returns True if anything changed."""
    if s.state not in OPEN_STATES:
        return False
    idle = timedelta(hours=settings.interview_idle_expiry_hours)
    if s.state == SessionState.PLANNED and at - s.created_at > idle:
        frm = _transition(s, SessionState.EXPIRED)
        s.ended_at, s.end_reason = at, "not_started"
        _record(db, s, "expire", frm, None)
        return True
    if (
        s.state in (SessionState.PAUSED, SessionState.INTERRUPTED)
        and s.paused_at
        and at - s.paused_at > idle
    ):
        frm = _transition(s, SessionState.EXPIRED)
        s.ended_at, s.end_reason = s.paused_at, "idle"
        _close_current(db, s)
        _record(db, s, "expire", frm, None)
        _make_report(db, s)
        return True
    if s.state == SessionState.ACTIVE:
        silent = (at - s.last_activity_at).total_seconds()
        if silent > settings.interview_interrupt_after_seconds:
            # Lost connection: stop the clock from the last confirmed activity.
            frm = _suspend(db, s, SessionState.INTERRUPTED, s.last_activity_at)
            _record(db, s, "auto_interrupt", frm, None)
            return True
        limit = s.duration_minutes * 60 + settings.interview_finishing_window_seconds
        if used_seconds(s, at) > limit:
            frm = _transition(s, SessionState.COMPLETED)
            s.ended_at, s.end_reason = at, "time_up"
            _close_current(db, s)
            _record(db, s, "time_up", frm, None)
            _make_report(db, s)
            return True
    return False


def _close_current(db: Session, s: InterviewSession) -> None:
    """Session ended mid-question: the open question is unanswered (draft kept), not wrong."""
    turn = _current(db, s)
    if turn is not None and turn.status == "asked":
        turn.status = "unanswered"


def load(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, settings: Settings
) -> InterviewSession:
    s = _get(db, user_id, session_id, lock=True)
    if tick(db, s, settings, now()):
        db.commit()
        s = _get(db, user_id, session_id)
    else:
        db.commit()
    return s


# ── questions ─────────────────────────────────────────────────────────────────────────────


def _ask(db: Session, s: InterviewSession, index: int, at: datetime) -> InterviewTurn | None:
    slots = s.plan["slots"]
    if index >= len(slots):
        return None
    slot = slots[index]
    qb = bank.load()
    qid = _adapt(db, s, slot)
    q = qb.questions[qid]
    turn = InterviewTurn(
        session_id=s.id,
        index=index,
        question_id=q.id,
        prompt=bank.render(q, slot),
        q_type=q.type,
        topic=q.topic,
        difficulty=q.difficulty,
        status="asked",
        followups=[],
        asked_at=at,
    )
    db.add(turn)
    s.current_index = index
    return turn


def _adapt(db: Session, s: InterviewSession, slot: dict[str, Any]) -> str:
    """Bounded difficulty adaptation from the previous answer's measurable evidence.

    Only English technical answers have key-point coverage; anything else keeps the plan.
    Difficulty never moves more than one step from what the user chose.
    """
    qid: str = slot["question_id"]
    if s.language != "en":
        return qid
    prev = db.scalars(
        select(InterviewTurn)
        .where(InterviewTurn.session_id == s.id, InterviewTurn.status == "answered")
        .order_by(InterviewTurn.index.desc())
    ).first()
    if prev is None:
        return qid
    qb = bank.load()
    pq = qb.questions.get(prev.question_id)
    if pq is None or not pq.key_points or pq.type != "technical":
        return qid
    hits = evaluate.key_point_hits(prev.answer or "", pq.key_points)
    cov = sum(hits) / len(hits)
    asked = set(
        db.scalars(select(InterviewTurn.question_id).where(InterviewTurn.session_id == s.id)).all()
    )
    alt = slot.get("harder") if cov >= 0.67 else slot.get("easier") if cov < 0.34 else None
    if (
        alt
        and alt not in asked
        and alt in qb.questions
        and abs(qb.questions[alt].difficulty - s.difficulty) <= 1
    ):
        return str(alt)
    return qid


def _followup_for(s: InterviewSession, turn: InterviewTurn, text: str) -> tuple[str, str] | None:
    """Pick one neutral, generic follow-up. Never reveals expected content."""
    if len(turn.followups) >= s.max_followups:
        return None
    prompts: dict[str, str] = bank.load().followups
    used = {f["key"] for f in turn.followups}
    words = _words(text)
    candidates: list[str] = []
    if turn.q_type in ("behavioral", "project", "hr"):
        st = evaluate.structure(text)
        if turn.q_type != "hr":
            if not st["action"]:
                candidates.append("your_part")
            if not st["result"]:
                candidates.append("result")
        if turn.q_type == "project":
            candidates.append("why")
        if words < 40:
            candidates.append("example")
    elif words < 25:
        candidates.append("more")
    for key in candidates:
        if key not in used and key in prompts:
            return key, prompts[key]
    return None


# ── client events ─────────────────────────────────────────────────────────────────────────


def apply_event(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, ev: Any, settings: Settings
) -> tuple[InterviewSession, dict[str, Any]]:
    """Apply one client event exactly once. Returns the session and a small outcome note."""
    s = _get(db, user_id, session_id, lock=True)
    dup = db.scalars(
        select(InterviewEvent).where(
            InterviewEvent.session_id == s.id, InterviewEvent.client_event_id == ev.client_event_id
        )
    ).first()
    if dup is not None:
        db.commit()
        return s, {"duplicate": True}
    at = now()
    if tick(db, s, settings, at):
        db.commit()
        s = _get(db, user_id, session_id, lock=True)
    outcome: dict[str, Any] = {}
    kind = ev.type
    frm = s.state

    if kind == "start":
        _transition(s, SessionState.ACTIVE)
        s.started_at = at
        _ask(db, s, 0, at)
    elif kind == "pause":
        _suspend(db, s, SessionState.PAUSED, at)
    elif kind == "interrupt":  # client saw a reload, going offline or backgrounding
        _suspend(db, s, SessionState.INTERRUPTED, at)
    elif kind == "resume":
        if s.state not in (SessionState.PAUSED, SessionState.INTERRUPTED):
            raise AppError(409, "invalid_transition", "This interview isn't paused.")
        _transition(s, SessionState.ACTIVE)
        _resume_clock(db, s, at)
    elif kind in ("answer", "skip"):
        if s.state != SessionState.ACTIVE:
            raise AppError(409, "not_active", "Resume the interview to answer.")
        turn = _current(db, s)
        if turn is None or turn.status != "asked" or ev.question_index != turn.index:
            raise AppError(409, "stale", "This question has moved on. Reload to continue.")
        outcome = _answer(
            db, s, turn, kind, (ev.text or "").strip(), at, ev.input_mode, ev.stt_confidence
        )
        if outcome.get("advance"):
            nxt = _ask(db, s, turn.index + 1, at)
            if nxt is None:
                _transition(s, SessionState.COMPLETED)
                s.ended_at, s.end_reason = at, "finished"
        s.version += 1
    elif kind == "end":
        if not ev.confirm:
            raise AppError(409, "confirm_required", "Confirm that you want to end early.")
        _transition(s, SessionState.COMPLETED)
        _resume_clock(db, s, at)
        s.ended_at, s.end_reason = at, "ended_early"
        _close_current(db, s)
    elif kind == "abandon":
        _transition(s, SessionState.ABANDONED)
        _resume_clock(db, s, at)
        s.ended_at, s.end_reason = at, "abandoned"
        _close_current(db, s)
    else:  # pragma: no cover - schema restricts the values
        raise AppError(422, "validation_error", "Unknown event.")

    if s.state == SessionState.ACTIVE:
        s.last_activity_at = at
    db.add(
        InterviewEvent(
            session_id=s.id,
            client_event_id=ev.client_event_id,
            kind=kind,
            from_state=frm,
            to_state=s.state,
        )
    )
    if s.state == SessionState.COMPLETED:
        _make_report(db, s)
    try:
        db.commit()
    except IntegrityError:  # a concurrent duplicate won the race: report it as a duplicate
        db.rollback()
        return _get(db, user_id, session_id), {"duplicate": True}
    outcome.pop("advance", None)
    log.info("interview_event", extra={"fields": {"kind": kind, "from": frm, "to": s.state}})
    return s, outcome


def _answer(
    db: Session,
    s: InterviewSession,
    turn: InterviewTurn,
    kind: str,
    text: str,
    at: datetime,
    input_mode: str = "text",
    stt_confidence: float | None = None,
) -> dict[str, Any]:
    conf = (
        round(stt_confidence, 2) if input_mode == "voice" and stt_confidence is not None else None
    )
    pending = (
        turn.followups[-1] if turn.followups and turn.followups[-1].get("answer") is None else None
    )
    if kind == "skip":
        if pending is not None:
            pending["answer"] = None
            pending["skipped"] = True
            turn.followups = list(turn.followups)
            _finish(turn, "answered", at)
        else:
            _finish(turn, "skipped", at)
        return {"advance": True}
    if not text:
        raise AppError(422, "validation_error", "Type an answer, or skip the question.")
    if pending is None and _words(text) < MIN_ANSWER_WORDS and not turn.reminded:
        turn.reminded = True  # neutral reminder, one retry (CLAUDE.md §9)
        turn.draft = text
        return {"reminder": REMINDER}
    if pending is not None:
        pending["answer"] = text[:20000]
        pending["input_mode"] = input_mode
        pending["stt_confidence"] = conf
        turn.followups = list(turn.followups)  # mark JSON column dirty
        turn.draft = None
        _finish(turn, "answered", at)
        return {"advance": True}
    turn.answer = text[:20000]
    turn.input_mode = input_mode
    turn.stt_confidence = conf
    turn.draft = None
    fu = _followup_for(s, turn, text)
    if fu is not None:
        turn.followups = [*turn.followups, {"key": fu[0], "prompt": fu[1], "answer": None}]
        return {"followup": fu[1]}
    _finish(turn, "answered", at)
    return {"advance": True}


def _finish(turn: InterviewTurn, status: str, at: datetime) -> None:
    turn.status = status
    turn.answered_at = at
    turn.answer_seconds = max(0.0, (at - turn.asked_at).total_seconds() - turn.paused_seconds)


def heartbeat(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, settings: Settings
) -> InterviewSession:
    s = _get(db, user_id, session_id, lock=True)
    at = now()
    if not tick(db, s, settings, at) and s.state == SessionState.ACTIVE:
        s.last_activity_at = at
    db.commit()
    return s


def save_draft(
    db: Session,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    index: int,
    text: str,
    settings: Settings,
) -> None:
    s = _get(db, user_id, session_id, lock=True)
    at = now()
    tick(db, s, settings, at)
    if s.state not in (SessionState.ACTIVE, SessionState.PAUSED, SessionState.INTERRUPTED):
        db.commit()
        raise AppError(409, "not_open", "This interview has ended.")
    turn = _current(db, s)
    if turn is None or turn.index != index or turn.status != "asked":
        db.commit()
        raise AppError(409, "stale", "This question has moved on.")
    turn.draft = text[:20000]
    if s.state == SessionState.ACTIVE:
        s.last_activity_at = at
    db.commit()


# ── views ─────────────────────────────────────────────────────────────────────────────────


def view(
    db: Session, s: InterviewSession, settings: Settings, outcome: dict[str, Any] | None = None
) -> dict[str, Any]:
    at = now()
    budget = s.duration_minutes * 60
    used = used_seconds(s, at)
    turn = _current(db, s) if s.state in OPEN_STATES and s.started_at else None
    question = None
    if turn is not None and turn.status == "asked":
        pending = next(
            (f for f in turn.followups if f.get("answer") is None and not f.get("skipped")), None
        )
        question = {
            "index": turn.index,
            "number": turn.index + 1,
            "type": turn.q_type,
            "topic": turn.topic,
            "text": turn.prompt,
            "followup": pending["prompt"] if pending else None,
            "draft": turn.draft,
        }
    slots = s.plan["slots"]
    idle = timedelta(hours=settings.interview_idle_expiry_hours)
    expires_at = None
    if s.state == SessionState.PLANNED:
        expires_at = s.created_at + idle
    elif s.state in (SessionState.PAUSED, SessionState.INTERRUPTED) and s.paused_at:
        expires_at = s.paused_at + idle
    out = {
        "id": str(s.id),
        "state": s.state,
        "version": s.version,
        "role_title": s.role_title,
        "role_slug": s.role_slug,
        "kind": s.kind,
        "difficulty": s.difficulty,
        "duration_minutes": s.duration_minutes,
        "language": s.language,
        "mode": s.mode,
        "strict": s.strict,
        "max_followups": s.max_followups,
        "question_count": len(slots),
        "plan": [
            {"number": i + 1, "type": sl["type"], "topic": sl["topic"]}
            for i, sl in enumerate(slots)
        ],
        "limitations": s.plan.get("limitations", []),
        "bank_version": s.plan.get("bank_version"),
        "bank_review_state": bank.load().review_state,
        "current": question,
        "answered_through": s.current_index,
        "time": {
            "budget_seconds": budget,
            "used_seconds": round(used),
            "remaining_seconds": max(0, round(budget - used)),
            "finishing_window_seconds": settings.interview_finishing_window_seconds,
            "time_up": used >= budget,
            "heartbeat_seconds": max(10, settings.interview_interrupt_after_seconds // 3),
        },
        "expires_at": expires_at.isoformat() if expires_at else None,
        "created_at": s.created_at.isoformat(),
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        "end_reason": s.end_reason,
        "has_report": s.state in (SessionState.COMPLETED, SessionState.EXPIRED),
    }
    if outcome:
        out["outcome"] = outcome
    if not s.strict and outcome and turn is not None:
        # Practice mode only: coaching on the previous answer.
        prev = db.scalars(
            select(InterviewTurn).where(
                InterviewTurn.session_id == s.id, InterviewTurn.index == s.current_index - 1
            )
        ).first()
        if prev is not None:
            out["coaching"] = _assess(s, prev).actions
    return out


def list_sessions(db: Session, user_id: uuid.UUID, settings: Settings) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(InterviewSession)
        .where(InterviewSession.user_id == user_id)
        .order_by(InterviewSession.created_at.desc())
        .limit(100)
    ).all()
    at = now()
    changed = False
    for s in rows:
        if s.state in OPEN_STATES:
            changed |= tick(db, s, settings, at)
    if changed:
        db.commit()
    out = []
    for s in rows:
        rep = _latest_report(db, s.id)
        out.append(
            {
                "id": str(s.id),
                "state": s.state,
                "role_title": s.role_title,
                "kind": s.kind,
                "difficulty": s.difficulty,
                "duration_minutes": s.duration_minutes,
                "language": s.language,
                "question_count": len(s.plan["slots"]),
                "created_at": s.created_at.isoformat(),
                "ended_at": s.ended_at.isoformat() if s.ended_at else None,
                "end_reason": s.end_reason,
                "key_point_coverage": rep.body["scores"]["key_point_coverage"] if rep else None,
                "answered": rep.body["scores"]["answered"] if rep else None,
            }
        )
    db.commit()
    return out


def delete_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    s = _get(db, user_id, session_id, lock=True)
    db.delete(s)  # turns, events, reports and disputes cascade
    db.commit()


# ── evaluation and reports ────────────────────────────────────────────────────────────────


def _assess(s: InterviewSession, t: InterviewTurn) -> evaluate.TurnAssessment:
    q = bank.load().questions.get(t.question_id)
    ta = evaluate.assess_turn(
        t.index,
        t.q_type,
        t.topic,
        t.prompt,
        list(q.key_points) if q else [],
        t.answer,
        t.status,
        s.language,
        [{"prompt": f["prompt"], "answer": f.get("answer") or ""} for f in t.followups],
    )
    ta = _with_input(ta, t)
    return ta


def _with_input(ta: evaluate.TurnAssessment, t: InterviewTurn) -> evaluate.TurnAssessment:
    ta.input_mode = t.input_mode
    ta.stt_confidence = t.stt_confidence
    if t.input_mode == "voice" and t.stt_confidence is not None and t.stt_confidence < 0.6:
        ta.notes.append(
            "Speech recognition was unsure about parts of this answer. It's assessed as the "
            "text you submitted; recognition quality never lowers a score."
        )
    return ta


def _conditions(s: InterviewSession) -> dict[str, Any]:
    return {
        "role_title": s.role_title,
        "role_slug": s.role_slug,
        "kind": s.kind,
        "difficulty": s.difficulty,
        "duration_minutes": s.duration_minutes,
        "language": s.language,
        "mode": s.mode,
        "strict": s.strict,
        "bank_version": s.plan.get("bank_version"),
        "end_reason": s.end_reason,
    }


def _build_body(db: Session, s: InterviewSession) -> dict[str, Any]:
    turns = _turns(db, s)
    assessed = [_assess(s, t) for t in turns]
    asked = {t.index for t in turns}
    not_reached = [
        {"number": i + 1, "type": sl["type"], "topic": sl["topic"]}
        for i, sl in enumerate(s.plan["slots"])
        if i not in asked
    ]
    limitations = list(s.plan.get("limitations", []))
    if not_reached:
        limitations.append(
            f"{len(not_reached)} planned question(s) were not reached, so those topics "
            "aren't covered."
        )
    body = evaluate.report(assessed, {"limitations": limitations, "conditions": _conditions(s)})
    body["not_reached"] = not_reached
    body["bank_review_state"] = bank.load().review_state
    return body


def _make_report(db: Session, s: InterviewSession) -> None:
    exists = db.scalars(
        select(InterviewReport.id).where(
            InterviewReport.session_id == s.id, InterviewReport.reassessment_of.is_(None)
        )
    ).first()
    if exists:
        return
    db.flush()
    db.add(
        InterviewReport(
            session_id=s.id,
            user_id=s.user_id,
            evaluator=evaluate.EVALUATOR,
            rubric_version=evaluate.RUBRIC_VERSION,
            body=_build_body(db, s),
        )
    )


def _latest_report(db: Session, session_id: uuid.UUID) -> InterviewReport | None:
    return db.scalars(
        select(InterviewReport)
        .where(InterviewReport.session_id == session_id, InterviewReport.reassessment_of.is_(None))
        .order_by(InterviewReport.created_at)
    ).first()


def _report_out(db: Session, r: InterviewReport) -> dict[str, Any]:
    disputes = db.scalars(select(ReportDispute).where(ReportDispute.report_id == r.id)).all()
    return {
        "id": str(r.id),
        "evaluator": r.evaluator,
        "rubric_version": r.rubric_version,
        "created_at": r.created_at.isoformat(),
        "reassessment_of": str(r.reassessment_of) if r.reassessment_of else None,
        **r.body,
        "disputes": [
            {
                "id": str(d.id),
                "turn_index": d.turn_index,
                "note": d.note,
                "status": d.status,
                "resolution": d.resolution,
                "created_at": d.created_at.isoformat(),
            }
            for d in disputes
        ],
    }


def get_report(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, settings: Settings
) -> dict[str, Any]:
    s = load(db, user_id, session_id, settings)
    original = _latest_report(db, s.id)
    if original is None:
        raise AppError(404, "not_found", "There's no report for this interview yet.")
    reassessments = db.scalars(
        select(InterviewReport)
        .where(InterviewReport.reassessment_of == original.id)
        .order_by(InterviewReport.created_at)
    ).all()
    return {
        "session": {
            "id": str(s.id),
            **_conditions(s),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
        },
        "report": _report_out(db, original),
        "reassessments": [_report_out(db, r) for r in reassessments],
        "comparable": _comparable(db, s),
    }


def _comparable(db: Session, s: InterviewSession) -> list[dict[str, Any]]:
    """Earlier sessions with the same role, type, language and difficulty within one step.

    Only reports from the same rubric version are compared; conditions are shown.
    """
    rows = db.scalars(
        select(InterviewSession)
        .where(
            InterviewSession.user_id == s.user_id,
            InterviewSession.id != s.id,
            InterviewSession.kind == s.kind,
            InterviewSession.role_title == s.role_title,
            InterviewSession.language == s.language,
            InterviewSession.state == SessionState.COMPLETED,
            InterviewSession.created_at < s.created_at,
        )
        .order_by(InterviewSession.created_at.desc())
        .limit(5)
    ).all()
    out = []
    for o in rows:
        if abs(o.difficulty - s.difficulty) > 1:
            continue
        rep = _latest_report(db, o.id)
        if rep is None or rep.rubric_version != evaluate.RUBRIC_VERSION:
            continue
        out.append(
            {
                "id": str(o.id),
                "ended_at": o.ended_at.isoformat() if o.ended_at else None,
                "difficulty": o.difficulty,
                "duration_minutes": o.duration_minutes,
                "key_point_coverage": rep.body["scores"]["key_point_coverage"],
                "answered": rep.body["scores"]["answered"],
                "total": rep.body["scores"]["total"],
            }
        )
    return out


def add_dispute(
    db: Session,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    turn_index: int,
    note: str,
    settings: Settings,
) -> dict[str, Any]:
    s = load(db, user_id, session_id, settings)
    original = _latest_report(db, s.id)
    if original is None:
        raise AppError(404, "not_found", "There's no report for this interview yet.")
    if not any(t["index"] == turn_index for t in original.body["turns"]):
        raise AppError(422, "validation_error", "That question isn't in this report.")
    open_count = db.scalars(
        select(ReportDispute.id).where(
            ReportDispute.report_id == original.id, ReportDispute.status == "open"
        )
    ).all()
    if len(open_count) >= 20:
        raise AppError(429, "rate_limited", "Too many open disputes on this report.")
    d = ReportDispute(
        report_id=original.id, user_id=user_id, turn_index=turn_index, note=note.strip()[:2000]
    )
    db.add(d)
    db.commit()
    return get_report(db, user_id, session_id, settings)


def reassess(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, settings: Settings
) -> dict[str, Any]:
    """Re-run the current evaluator. The original report is kept unchanged; the new result is
    stored separately. Open disputes are marked with the outcome."""
    s = load(db, user_id, session_id, settings)
    original = _latest_report(db, s.id)
    if original is None:
        raise AppError(404, "not_found", "There's no report for this interview yet.")
    count = len(
        db.scalars(
            select(InterviewReport.id).where(InterviewReport.reassessment_of == original.id)
        ).all()
    )
    if count >= 5:
        raise AppError(
            429, "rate_limited", "This report has been reassessed the maximum number of times."
        )
    body = _build_body(db, s)
    same = body["turns"] == original.body["turns"] and original.evaluator == evaluate.EVALUATOR
    body["reassessment_note"] = (
        "Reassessed with the same deterministic evaluator, so the result is unchanged. An AI "
        "evaluator that could judge correctness isn't available yet."
        if same
        else "Reassessed with the current evaluator. The original report is unchanged."
    )
    db.add(
        InterviewReport(
            session_id=s.id,
            user_id=user_id,
            evaluator=evaluate.EVALUATOR,
            rubric_version=evaluate.RUBRIC_VERSION,
            body=body,
            reassessment_of=original.id,
        )
    )
    for d in db.scalars(
        select(ReportDispute).where(
            ReportDispute.report_id == original.id, ReportDispute.status == "open"
        )
    ).all():
        d.status = "reassessed"
        d.resolution = body["reassessment_note"]
    db.commit()
    return get_report(db, user_id, session_id, settings)


def setup_options(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    goals = db.scalars(
        select(CareerGoal)
        .where(CareerGoal.user_id == user_id)
        .order_by(CareerGoal.is_primary.desc())
    ).all()
    projects = db.scalars(
        select(Project.name).where(
            Project.user_id == user_id, Project.review_state == ReviewState.CONFIRMED
        )
    ).all()
    cat = load_catalogue()
    qb = bank.load()
    topics = sorted({q.topic for q in qb.questions.values() if q.type != "project"})
    return {
        "goals": [
            {
                "id": str(g.id),
                "title": g.target_role,
                "role_slug": g.role_slug,
                "is_primary": g.is_primary,
            }
            for g in goals
        ],
        "roles": sorted(r.title for r in cat.roles.values()),
        "types": list(bank.TYPES),
        "durations": list(bank.DURATIONS),
        "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
        "topics": topics,
        "has_projects": bool(projects),
        # Voice runs only with on-device recognition in the browser; the page checks support.
        "voice_note": "Voice needs on-device speech recognition (recent Chrome on a computer). "
        "Your audio stays on your device; only the text you submit is saved.",
        "bank_version": qb.version,
        "bank_review_state": qb.review_state,
    }


def active_session(db: Session, user_id: uuid.UUID, settings: Settings) -> dict[str, Any] | None:
    rows = db.scalars(
        select(InterviewSession)
        .where(InterviewSession.user_id == user_id, InterviewSession.state.in_(list(OPEN_STATES)))
        .order_by(InterviewSession.last_activity_at.desc())
    ).all()
    at = now()
    for s in rows:
        tick(db, s, settings, at)
    db.commit()
    for s in rows:
        if s.state in OPEN_STATES:
            return view(db, s, settings)
    return None
