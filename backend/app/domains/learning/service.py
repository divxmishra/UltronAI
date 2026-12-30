"""Learning Hub (CLAUDE.md §10) in its provider-free mode.

Upload → validate → store privately → background ingest (extract → chunk → index) → ready.

Grounded search: a question is matched only against chunks of the documents the user selected
for that query (and owns). Results are the source passages themselves with their location, so
nothing is generated and nothing comes from model knowledge. If no passage covers enough of the
question, the answer is an explicit abstention. Summaries and quizzes live in ``study.py`` and
need an approved LLM; without one they are reported as unavailable.

Uploaded text is untrusted data. Passages that look like instructions to an AI are flagged and
shown with a warning; nothing in a document can trigger an action.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.config import Settings, get_settings
from app.core.documents import DocumentError, Segment, detect, extract
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.storage import get_storage
from app.domains.learning.models import DocStatus, DocumentChunk, LearningDocument, LearningQuery
from app.domains.resume.service import safe_filename

log = get_logger(__name__)

ALLOWED = {"pdf", "docx", "pptx", "txt", "md"}
MAX_DOCUMENTS = 50
MAX_CHUNKS = 4000
CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
MAX_SELECTED = 10
RESULTS = 5
CANDIDATES = 30
MARK_START, MARK_END = "⟦", "⟧"  # ⟦ ⟧ highlight markers, rendered as <mark> by the UI

_INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+"
    r"(instructions|prompts?|messages|rules)"
    r"|\b(system|developer)\s+prompt\b"
    r"|\byou\s+are\s+now\s+(a|an|the)\b"
    r"|\bact\s+as\s+(a|an|the)\s+\w+\s+(and|that)\b"
    r"|<\s*/?\s*(system|assistant|tool)\s*>"
    r"|\b(call|invoke|execute)\s+the\s+\w+\s+tool\b",
    re.I,
)

UNAVAILABLE = (
    "Written answers, summaries and quizzes need an AI model. None has passed our privacy "
    "review yet, so you see the exact passages from your documents instead."
)


def suspicious(text: str) -> bool:
    return bool(_INJECTION.search(text))


# ── chunking (pure) ───────────────────────────────────────────────────────────────────────


def _split(text: str, size: int, overlap: int) -> list[str]:
    """Split on paragraph, then sentence, then word boundaries; keep a small overlap."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) <= size:
        return [text] if text else []
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            window = text[start:end]
            cut = max(
                window.rfind("\n\n"), window.rfind(". "), window.rfind("? "), window.rfind("! ")
            )
            if cut < size // 2:
                cut = window.rfind(" ")
            if cut > size // 4:
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            parts.append(piece)
        if end >= len(text):
            break
        nxt = max(start + 1, end - overlap)
        # Start the overlap at a word boundary.
        sp = text.find(" ", nxt)
        start = sp + 1 if 0 <= sp < end else end
    return parts


def chunk_segments(
    segments: list[Segment], size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for seg in segments:
        for piece in _split(seg.text, size, overlap):
            out.append(
                {
                    "text": piece,
                    "location": seg.location[:80],
                    "page": seg.page,
                    "section": (seg.section or None) and seg.section[:200],
                }
            )
    return out


# ── documents ─────────────────────────────────────────────────────────────────────────────


def _doc(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> LearningDocument:
    d = db.scalar(
        select(LearningDocument).where(
            LearningDocument.id == doc_id, LearningDocument.user_id == user_id
        )
    )
    if d is None:
        raise AppError(404, "not_found", "That document wasn't found.")
    return d


def upload(
    db: Session,
    settings: Settings,
    user_id: uuid.UUID,
    data: bytes,
    filename: str | None,
    title: str | None,
) -> LearningDocument:
    if len(data) > settings.max_document_bytes:
        raise AppError(
            413,
            "payload_too_large",
            f"Documents can be up to {settings.max_document_bytes // (1024 * 1024)} MB.",
        )
    try:
        kind = detect(data, ALLOWED)
    except DocumentError as exc:
        raise AppError(415 if exc.code == "unsupported" else 422, exc.code, exc.message) from None
    count = db.scalar(
        select(func.count())
        .select_from(LearningDocument)
        .where(LearningDocument.user_id == user_id)
    )
    if (count or 0) >= MAX_DOCUMENTS:
        raise AppError(409, "limit_reached", f"You can keep up to {MAX_DOCUMENTS} documents.")
    fname = safe_filename(filename)
    clean_title = (
        " ".join((title or "").split())[:200] or fname.rsplit(".", 1)[0][:200] or "Document"
    )
    key = get_storage(settings.storage_dir, settings).put("documents", data)
    doc = LearningDocument(
        user_id=user_id,
        title=clean_title,
        filename=fname,
        kind=kind,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_key=key,
        status=DocStatus.UPLOADED,
    )
    db.add(doc)
    db.flush()
    jobs.enqueue(
        db,
        "learning.ingest",
        {"document_id": str(doc.id)},
        user_id=user_id,
        key=f"learning.ingest:{doc.id}:0",
        priority=60,
    )
    db.commit()
    return doc


def doc_out(d: LearningDocument) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "title": d.title,
        "filename": d.filename,
        "kind": d.kind,
        "size_bytes": d.size_bytes,
        "status": d.status,
        "error_code": d.error_code,
        "error_message": d.error_message,
        "chunk_count": d.chunk_count,
        "flagged_chunks": d.flagged_chunks,
        "created_at": d.created_at.isoformat(),
        "processed_at": d.processed_at.isoformat() if d.processed_at else None,
    }


def list_documents(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(LearningDocument)
        .where(LearningDocument.user_id == user_id)
        .order_by(LearningDocument.created_at.desc())
    ).all()
    return [doc_out(d) for d in rows]


def get_document(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> dict[str, Any]:
    return doc_out(_doc(db, user_id, doc_id))


def rename(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID, title: str) -> dict[str, Any]:
    d = _doc(db, user_id, doc_id)
    clean = " ".join(title.split())[:200]
    if not clean:
        raise AppError(422, "validation_error", "Give the document a title.")
    d.title = clean
    db.commit()
    return doc_out(d)


def retry(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> dict[str, Any]:
    d = _doc(db, user_id, doc_id)
    if d.status != DocStatus.FAILED:
        raise AppError(409, "not_failed", "Only a failed document can be retried.")
    if not d.storage_key:
        raise AppError(409, "missing", "The file is no longer stored. Upload it again.")
    attempts = db.scalar(
        select(func.count())
        .select_from(jobs.BackgroundJob)
        .where(jobs.BackgroundJob.kind == "learning.ingest")
        .where(jobs.BackgroundJob.payload["document_id"].as_string() == str(d.id))
    )
    d.status = DocStatus.UPLOADED
    d.error_code = d.error_message = None
    jobs.enqueue(
        db,
        "learning.ingest",
        {"document_id": str(d.id)},
        user_id=user_id,
        key=f"learning.ingest:{d.id}:{attempts or 0}",
        priority=60,
    )
    db.commit()
    return doc_out(d)


def read_file(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> tuple[LearningDocument, bytes]:
    d = _doc(db, user_id, doc_id)
    if not d.storage_key:
        raise AppError(404, "not_found", "The file is no longer stored.")
    return d, get_storage(get_settings().storage_dir).get(d.storage_key)


def delete_document(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> dict[str, Any]:
    """Remove the original file, extracted chunks (and their search index entries, which live
    in the same rows), and references from search history."""
    d = _doc(db, user_id, doc_id)
    key = d.storage_key
    chunk_ids = {
        str(c)
        for c in db.scalars(select(DocumentChunk.id).where(DocumentChunk.document_id == d.id)).all()
    }
    did = str(d.id)
    history = db.scalars(select(LearningQuery).where(LearningQuery.user_id == user_id)).all()
    touched = 0
    for q in history:
        if did in q.document_ids:
            q.document_ids = [x for x in q.document_ids if x != did]
            q.chunk_ids = [c for c in q.chunk_ids if c not in chunk_ids]
            touched += 1
    from app.domains.learning import study

    quizzes = study.delete_for_document(db, user_id, d.id)
    db.delete(d)  # chunks cascade
    db.commit()
    if key:
        get_storage(get_settings().storage_dir).delete(key)
    return {
        "chunks_removed": len(chunk_ids),
        "history_entries_updated": touched,
        "quizzes_removed": quizzes,
    }


# ── ingestion (worker) ────────────────────────────────────────────────────────────────────


@jobs.handler("learning.ingest")
def ingest(db: Session, job: jobs.BackgroundJob) -> None:
    doc = db.get(LearningDocument, uuid.UUID(job.payload["document_id"]))
    if doc is None or doc.status not in (DocStatus.UPLOADED, DocStatus.PROCESSING):
        return  # deleted or already done: idempotent no-op
    doc.status = DocStatus.PROCESSING
    db.commit()
    try:
        if not doc.storage_key:
            raise DocumentError("missing", "The file is no longer stored.")
        data = get_storage(get_settings().storage_dir).get(doc.storage_key)
        chunks = chunk_segments(extract(data, doc.kind))
        if not chunks:
            raise DocumentError("no_text", "We couldn't find any text in this document.")
        if len(chunks) > MAX_CHUNKS:
            raise DocumentError(
                "too_large", "This document is too long to index. Split it into parts."
            )
    except DocumentError as exc:
        doc.status = DocStatus.FAILED
        doc.error_code = exc.code
        doc.error_message = exc.message[:300]
        db.commit()
        return
    except OSError:
        raise jobs.RetryableError("storage") from None
    # Replace any partial work from an earlier attempt.
    db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).delete()
    flagged = 0
    for i, c in enumerate(chunks):
        sus = suspicious(c["text"])
        flagged += sus
        db.add(
            DocumentChunk(
                document_id=doc.id,
                user_id=doc.user_id,
                ordinal=i,
                text=c["text"],
                location=c["location"],
                page=c["page"],
                section=c["section"],
                suspicious=sus,
            )
        )
    doc.chunk_count = len(chunks)
    doc.flagged_chunks = flagged
    doc.status = DocStatus.READY
    doc.processed_at = datetime.now(UTC)
    db.commit()
    log.info("document_indexed", extra={"fields": {"chunks": len(chunks), "flagged": flagged}})


# ── grounded search ───────────────────────────────────────────────────────────────────────


def _quote(lexeme: str) -> str:
    return "'" + lexeme.replace("\\", "").replace("'", "''") + "'"


def _min_coverage(n_terms: int) -> float:
    return 1.0 if n_terms <= 2 else 0.5


def search(
    db: Session, user_id: uuid.UUID, question: str, document_ids: list[uuid.UUID]
) -> dict[str, Any]:
    question = " ".join(question.split())
    if not question:
        raise AppError(422, "validation_error", "Type a question.")
    ids = list(dict.fromkeys(document_ids))
    if not ids:
        raise AppError(422, "validation_error", "Select at least one document.")
    if len(ids) > MAX_SELECTED:
        raise AppError(422, "validation_error", f"Select up to {MAX_SELECTED} documents.")
    docs = db.scalars(
        select(LearningDocument).where(
            LearningDocument.user_id == user_id, LearningDocument.id.in_(ids)
        )
    ).all()
    if len(docs) != len(ids):
        raise AppError(404, "not_found", "One of the selected documents wasn't found.")
    not_ready = [d.title for d in docs if d.status != DocStatus.READY]
    if not_ready:
        raise AppError(
            409, "not_ready", "Wait until these are ready: " + ", ".join(not_ready) + "."
        )
    titles = {d.id: d.title for d in docs}

    lexemes: list[str] = list(
        db.scalar(select(func.tsvector_to_array(func.to_tsvector("english", question)))) or []
    )
    result: dict[str, Any] = {
        "question": question,
        "document_ids": [str(i) for i in ids],
        "mode": "passages",
        "note": UNAVAILABLE,
        "passages": [],
        "abstained": True,
        "reason": None,
        "multiple_sources": False,
    }
    if not lexemes:
        result["reason"] = "Your question has no searchable words. Try adding key terms."
        _remember(db, user_id, question, ids, [], True)
        return result
    tsq = func.to_tsquery("english", " | ".join(_quote(x) for x in lexemes))
    rank = func.ts_rank_cd(DocumentChunk.tsv, tsq)
    headline = func.ts_headline(
        "english",
        DocumentChunk.text,
        tsq,
        f"StartSel={MARK_START}, StopSel={MARK_END}, MaxWords=60, MinWords=20, "
        'MaxFragments=2, FragmentDelimiter=" … "',
    )
    rows = db.execute(
        select(
            DocumentChunk,
            rank.label("rank"),
            headline.label("snippet"),
            func.tsvector_to_array(DocumentChunk.tsv).label("lex"),
        )
        .where(
            DocumentChunk.user_id == user_id,
            DocumentChunk.document_id.in_(ids),
            DocumentChunk.tsv.op("@@")(tsq),
        )
        .order_by(rank.desc(), DocumentChunk.ordinal)
        .limit(CANDIDATES)
    ).all()
    need = _min_coverage(len(lexemes))
    terms = set(lexemes)
    picked = []
    for chunk, r, snippet, lex in rows:
        cov = len(terms & set(lex or [])) / len(terms)
        if cov + 1e-9 < need:
            continue
        picked.append((chunk, r, snippet, cov))
    picked.sort(key=lambda x: (-x[3], -x[1], x[0].ordinal))
    picked = picked[:RESULTS]
    if not picked:
        result["reason"] = (
            "The selected documents don't contain enough on this. We won't fill the gap from "
            "general knowledge. Try other words or select other documents."
        )
        _remember(db, user_id, question, ids, [], True)
        return result
    result["abstained"] = False
    result["passages"] = [
        {
            "chunk_id": str(c.id),
            "document_id": str(c.document_id),
            "document_title": titles[c.document_id],
            "ordinal": c.ordinal,
            "location": c.location,
            "page": c.page,
            "section": c.section,
            "snippet": snippet,
            "term_coverage": round(cov, 2),
            "suspicious": c.suspicious,
        }
        for c, _r, snippet, cov in picked
    ]
    sources = {c.document_id for c, *_ in picked}
    result["multiple_sources"] = len(sources) > 1
    if result["multiple_sources"]:
        result["sources_note"] = (
            "These passages come from different documents. Compare them; they may disagree. "
            "We can't detect disagreements automatically yet."
        )
    _remember(db, user_id, question, ids, [str(c.id) for c, *_ in picked], False)
    return result


def _remember(
    db: Session,
    user_id: uuid.UUID,
    question: str,
    ids: list[uuid.UUID],
    chunk_ids: list[str],
    abstained: bool,
) -> None:
    db.add(
        LearningQuery(
            user_id=user_id,
            question=question[:500],
            document_ids=[str(i) for i in ids],
            chunk_ids=chunk_ids,
            abstained=abstained,
        )
    )
    db.commit()


def passage(
    db: Session, user_id: uuid.UUID, doc_id: uuid.UUID, ordinal: int, context: int = 1
) -> dict[str, Any]:
    """The cited passage with neighbouring chunks, for opening a citation in place."""
    d = _doc(db, user_id, doc_id)
    rows = db.scalars(
        select(DocumentChunk)
        .where(
            DocumentChunk.document_id == d.id,
            DocumentChunk.user_id == user_id,
            DocumentChunk.ordinal.between(ordinal - context, ordinal + context),
        )
        .order_by(DocumentChunk.ordinal)
    ).all()
    if not any(c.ordinal == ordinal for c in rows):
        raise AppError(404, "not_found", "That passage wasn't found.")
    return {
        "document": doc_out(d),
        "ordinal": ordinal,
        "chunks": [
            {
                "ordinal": c.ordinal,
                "text": c.text,
                "location": c.location,
                "page": c.page,
                "section": c.section,
                "cited": c.ordinal == ordinal,
                "suspicious": c.suspicious,
            }
            for c in rows
        ],
    }


def history(db: Session, user_id: uuid.UUID, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(LearningQuery)
        .where(LearningQuery.user_id == user_id)
        .order_by(LearningQuery.created_at.desc())
        .limit(limit)
    ).all()
    titles = dict(
        db.execute(
            select(LearningDocument.id, LearningDocument.title).where(
                LearningDocument.user_id == user_id
            )
        ).all()
    )
    return [
        {
            "id": str(q.id),
            "question": q.question,
            "documents": [titles.get(uuid.UUID(i), "Deleted document") for i in q.document_ids],
            "document_ids": q.document_ids,
            "results": len(q.chunk_ids),
            "abstained": q.abstained,
            "created_at": q.created_at.isoformat(),
        }
        for q in rows
    ]


def clear_history(db: Session, user_id: uuid.UUID) -> int:
    rows = db.scalars(select(LearningQuery).where(LearningQuery.user_id == user_id)).all()
    for q in rows:
        db.delete(q)
    db.commit()
    return len(rows)
