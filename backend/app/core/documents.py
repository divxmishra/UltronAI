"""Untrusted document validation and text extraction (CLAUDE.md §6, §10, §16).

- Type is decided by the file's actual signature/structure, never by its extension.
- Office files are read as ZIP archives with entry-count, size and compression-ratio
  limits (zip-bomb defence). Macro-enabled packages are rejected. Nothing is executed.
- XML is parsed with defusedxml (no entity expansion, no external entities).
- Output is plain text segments with a location (page, slide, paragraph or line range)
  so later features can cite exactly where text came from.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass

from defusedxml import ElementTree

MAX_ZIP_ENTRIES = 2000
MAX_ZIP_TOTAL = 60 * 1024 * 1024
MAX_ZIP_RATIO = 120
MAX_PDF_PAGES = 300
MAX_TEXT_CHARS = 2_000_000

KINDS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain",
    "md": "text/markdown",
}


class DocumentError(Exception):
    """A user-explainable rejection. ``code`` is stable; ``message`` is plain language."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Segment:
    text: str
    location: str  # e.g. "page 2", "slide 3", "paragraphs 4-9", "lines 1-40"
    page: int | None = None
    section: str | None = None


def _check_zip(data: bytes) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise DocumentError("corrupt", "This file looks damaged and can't be read.") from None
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise DocumentError("too_complex", "This file has too many parts to process safely.")
    total = 0
    for info in infos:
        if info.flag_bits & 0x1:
            raise DocumentError("encrypted", "Password-protected files aren't supported.")
        total += info.file_size
        if info.compress_size and info.file_size / info.compress_size > MAX_ZIP_RATIO:
            raise DocumentError("too_complex", "This file expands too much to process safely.")
        name = info.filename.lower()
        # printerSettings*.bin and embedded objects are inert here (we only read XML text);
        # macro projects and ActiveX controls are refused outright.
        if name.endswith("vbaproject.bin") or "/activex/" in name:
            raise DocumentError(
                "macro",
                "Files with macros or embedded programs aren't accepted. Save as .docx/.pptx.",
            )
    if total > MAX_ZIP_TOTAL:
        raise DocumentError("too_large", "This file is too large once unpacked.")
    return zf


def detect(data: bytes, allowed: set[str]) -> str:
    """Return the document kind from content, or raise DocumentError."""
    if not data:
        raise DocumentError("empty", "The file is empty.")
    kind: str | None = None
    if data[:5] == b"%PDF-":
        kind = "pdf"
    elif data[:4] == b"PK\x03\x04":
        zf = _check_zip(data)
        names = set(zf.namelist())
        if "[Content_Types].xml" not in names:
            raise DocumentError("unsupported", "This file type isn't supported.")
        ctypes = zf.read("[Content_Types].xml").decode("utf-8", "replace").lower()
        if "macroenabled" in ctypes:
            raise DocumentError(
                "macro", "Files with macros aren't accepted. Save as .docx/.pptx and try again."
            )
        if "word/document.xml" in names:
            kind = "docx"
        elif "ppt/presentation.xml" in names:
            kind = "pptx"
    else:
        text = _decode_text(data)
        if text is not None:
            kind = "md" if _looks_markdown(text) else "txt"
    if kind is None or kind not in allowed:
        raise DocumentError(
            "unsupported", "This file type isn't supported. Use PDF, DOCX, PPTX, TXT or Markdown."
        )
    return kind


def _decode_text(data: bytes) -> str | None:
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    elif data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in data[:8192]:
        return None  # binary
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    control = sum(1 for ch in text[:8192] if ord(ch) < 32 and ch not in "\r\n\t\f")
    return None if control > 8 else text


def _looks_markdown(text: str) -> bool:
    return bool(re.search(r"(?m)^(#{1,6} |\* |- |\d+\. |```|> )", text[:20000]))


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _docx(data: bytes) -> list[Segment]:
    zf = _check_zip(data)
    root = ElementTree.fromstring(zf.read("word/document.xml"))
    paragraphs: list[str] = []
    for p in root.iter(f"{W}p"):
        parts = []
        for node in p.iter():
            if node.tag == f"{W}t" and node.text:
                parts.append(node.text)
            elif node.tag in (f"{W}tab",):
                parts.append("\t")
            elif node.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            paragraphs.append(line)
    return _chunk_lines(paragraphs, "paragraphs")


def _pptx(data: bytes) -> list[Segment]:
    zf = _check_zip(data)
    slides = sorted(
        (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
        key=lambda n: int(re.findall(r"\d+", n)[-1]),
    )
    out = []
    for i, name in enumerate(slides, start=1):
        root = ElementTree.fromstring(zf.read(name))
        paras = []
        for p in root.iter(f"{A}p"):
            line = "".join(t.text or "" for t in p.iter(f"{A}t")).strip()
            if line:
                paras.append(line)
        if paras:
            out.append(Segment("\n".join(paras), f"slide {i}", page=i))
    return out


def _pdf(data: bytes) -> list[Segment]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise DocumentError("encrypted", "Password-protected PDFs aren't supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentError("too_large", f"PDFs over {MAX_PDF_PAGES} pages aren't supported.")
        out = []
        for i, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                out.append(Segment(text, f"page {i}", page=i))
        return out
    except DocumentError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError):
        raise DocumentError("corrupt", "This PDF looks damaged and can't be read.") from None


def _chunk_lines(lines: list[str], unit: str, size: int = 40) -> list[Segment]:
    out = []
    for start in range(0, len(lines), size):
        block = lines[start : start + size]
        out.append(Segment("\n".join(block), f"{unit} {start + 1}-{start + len(block)}"))
    return out


def _plain(data: bytes) -> list[Segment]:
    text = _decode_text(data) or ""
    lines = text.replace("\r\n", "\n").split("\n")
    return _chunk_lines(lines, "lines", size=60)


def extract(data: bytes, kind: str) -> list[Segment]:
    if kind == "pdf":
        segments = _pdf(data)
    elif kind == "docx":
        segments = _docx(data)
    elif kind == "pptx":
        segments = _pptx(data)
    else:
        segments = _plain(data)
    total = sum(len(s.text) for s in segments)
    if total == 0:
        raise DocumentError(
            "no_text",
            "No text could be read. Scanned images aren't supported yet; try a text-based file.",
        )
    if total > MAX_TEXT_CHARS:
        raise DocumentError("too_large", "This document has too much text to process.")
    return [s for s in segments if s.text.strip()]
