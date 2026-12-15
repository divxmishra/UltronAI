"""Upload validation, malicious files and text extraction (CLAUDE.md §16 file uploads)."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.core.documents import DocumentError, detect, extract
from app.core.storage import LocalStorage
from app.domains.resume import parser
from tests import doc_fixtures as fx

ALL = {"pdf", "docx", "pptx", "txt", "md"}


def test_detects_by_content_not_extension() -> None:
    assert detect(fx.pdf([["Hello"]]), ALL) == "pdf"
    assert detect(fx.docx(["Hello"]), ALL) == "docx"
    assert detect(fx.pptx([["Hello"]]), ALL) == "pptx"
    assert detect(b"plain text resume\nline two", ALL) == "txt"
    assert detect(b"# Title\n\n- item", ALL) == "md"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "empty"),
        (b"MZ\x90\x00\x03\x00\x00\x00\x04\x00", "unsupported"),  # Windows executable
        (b"\x89PNG\r\n\x1a\n\x00\x00", "unsupported"),
        (b"PK\x03\x04garbage", "corrupt"),
    ],
)
def test_rejects_unsupported_and_corrupt(data: bytes, code: str) -> None:
    with pytest.raises(DocumentError) as exc:
        detect(data, ALL)
    assert exc.value.code == code


def test_rejects_macro_documents() -> None:
    with pytest.raises(DocumentError) as exc:
        detect(fx.docx(["x"], macro=True), ALL)
    assert exc.value.code == "macro"


def test_rejects_zip_bomb() -> None:
    with pytest.raises(DocumentError) as exc:
        detect(fx.zip_bomb(), ALL)
    assert exc.value.code in ("too_complex", "too_large")


def test_rejects_encrypted_zip_entries() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "x")
    # zipfile resets flag bits on write, so set the "encrypted" bit in the raw headers.
    data = bytearray(buf.getvalue())
    for sig, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        pos = data.find(sig)
        while pos != -1:
            data[pos + offset] |= 0x1
            pos = data.find(sig, pos + 4)
    with pytest.raises(DocumentError) as exc:
        detect(bytes(data), ALL)
    assert exc.value.code == "encrypted"


def test_xml_entity_expansion_is_blocked() -> None:
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>&lol2;</w:t></w:r></w:p></w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", bomb)
    with pytest.raises(Exception) as exc:  # defusedxml refuses entity declarations
        extract(buf.getvalue(), "docx")
    assert "Entit" in type(exc.value).__name__ or "entit" in str(exc.value).lower()


def test_extract_with_locations() -> None:
    segs = extract(fx.pdf([["Page one text"], ["Page two text"]]), "pdf")
    assert [s.location for s in segs] == ["page 1", "page 2"]
    assert "Page two text" in segs[1].text
    segs = extract(fx.pptx([["Slide A"], ["Slide B", "more"]]), "pptx")
    assert [s.location for s in segs] == ["slide 1", "slide 2"]
    segs = extract(fx.docx(["First", "Second"]), "docx")
    assert segs[0].location == "paragraphs 1-2" and "Second" in segs[0].text


def test_no_text_is_explained() -> None:
    with pytest.raises(DocumentError) as exc:
        extract(fx.pdf([[]]), "pdf")
    assert exc.value.code == "no_text"


def test_storage_keys_are_server_generated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = LocalStorage(tmp_path)
    key = store.put("resumes", b"abc")
    assert store.get(key) == b"abc"
    for bad in ("../etc/passwd", "resumes/../../x", "resumes/zz/" + "a" * 32, "/abs/path"):
        with pytest.raises(ValueError):
            store.get(bad)
    with pytest.raises(ValueError):
        store.put("../x", b"")
    store.delete(key)
    assert not store.exists(key)


# --- parser -----------------------------------------------------------------------------


def _by_kind(props: list[parser.Proposal], kind: str) -> list[parser.Proposal]:
    return [p for p in props if p.kind == kind]


def test_parser_extracts_sections_without_inventing() -> None:
    props = parser.parse(fx.SAMPLE_RESUME)
    edu = _by_kind(props, "education")
    btech = next(p for p in edu if p.values["level"] == "undergraduate")
    assert btech.values["score"] == "8.4" and btech.values["grading_system"] == "cgpa_10"
    assert "ABC Institute" in btech.values["institution"]
    assert "status" in btech.uncertain  # inferred, so flagged
    xii = next(p for p in edu if p.values["level"] == "higher_secondary")
    assert xii.values["score"] == "88" and xii.values["grading_system"] == "percentage"

    skills = {p.values["name"].lower() for p in _by_kind(props, "skills")}
    assert {"python", "sql", "javascript", "git", "docker", "power bi"} <= skills
    # Mentioned only in passing → lower confidence
    passive = [p for p in _by_kind(props, "skills") if p.values["name"].lower() == "pandas"]
    assert passive and passive[0].confidence < 0.8
    assert all("level" not in p.values for p in _by_kind(props, "skills"))  # never inferred

    exp = _by_kind(props, "experience")
    assert len(exp) == 1
    e = exp[0]
    assert e.values["kind"] == "internship"
    assert e.values["title"] == "Data Analyst Intern"
    assert e.values["organization"] == "Acme Pvt Ltd"
    assert (e.values["start_month"], e.values["end_month"]) == ("2024-01", "2024-06")

    proj = _by_kind(props, "projects")
    assert proj[0].values["name"] == "Sales Forecasting Dashboard"
    assert proj[0].values["url"] == "https://github.com/example/sales-forecast"

    cert = _by_kind(props, "certifications")
    assert cert[0].values == {"name": "Google Data Analytics Certificate", "issuer": "Coursera"}


def test_parser_bare_years_do_not_become_months() -> None:
    props = parser.parse("EXPERIENCE\nDeveloper at Foo Ltd, 2019 - 2021\n")
    e = _by_kind(props, "experience")[0]
    assert "start_month" not in e.values and "start_month" in e.uncertain


def test_parser_passive_scan_avoids_ambiguous_words() -> None:
    props = parser.parse(
        "SUMMARY\nI joined in Spring 2023 and enjoy rest days with my node of friends."
    )
    assert _by_kind(props, "skills") == []
