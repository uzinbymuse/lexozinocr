from __future__ import annotations

from pathlib import Path

import pytest

from lexo.proofread import (
    ProofreadSession,
    ReferenceFormatError,
    load_reference,
    parse_marked_text,
    render_corrections_report,
)
from lexo.proofread.review import compute_differences


def test_marked_text_splits_on_page_headings() -> None:
    doc = parse_marked_text(
        "## Page 1\n\nHello world\n\n## Page 2\n\nSecond page\n",
    )
    assert [page.number for page in doc.pages] == [1, 2]
    assert doc.pages[0].text == "Hello world"
    assert doc.pages[1].text == "Second page"


def test_marked_text_requires_markers() -> None:
    with pytest.raises(ReferenceFormatError, match="## Page N"):
        parse_marked_text("Hello world\nNo page markers here\n")


def test_load_marked_txt(tmp_path: Path) -> None:
    path = tmp_path / "ref.txt"
    path.write_text("## Page 1\n\nမြန်မာ\n", encoding="utf-8")
    doc = load_reference(path)
    assert doc.source_format == "marked-text"
    assert doc.pages[0].text == "မြန်မာ"


def test_docx_reference_splits_only_on_explicit_breaks(tmp_path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_BREAK

    path = tmp_path / "ref.docx"
    document = Document()
    document.add_paragraph("First page text")
    break_paragraph = document.add_paragraph()
    break_paragraph.add_run().add_break(WD_BREAK.PAGE)
    document.add_paragraph("Second page text")
    document.save(path)

    doc = load_reference(path)
    assert doc.source_format == "docx"
    assert [page.text.strip() for page in doc.pages] == ["First page text", "Second page text"]


def test_docx_without_explicit_break_is_rejected(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "ref.docx"
    document = Document()
    document.add_paragraph("One")
    document.add_paragraph("Two")
    document.save(path)

    with pytest.raises(ReferenceFormatError, match="marked .md"):
        load_reference(path)


def test_replace_difference_accept_updates_text() -> None:
    differences = compute_differences(1, "Hello wurld", "Hello world")
    assert len(differences) == 1
    assert differences[0].kind == "replace"
    assert differences[0].before == "wurld"
    assert differences[0].after == "world"

    session = ProofreadSession(
        parse_marked_text("## Page 1\n\nHello world\n"),
        {0: "Hello wurld"},
    )
    review = session.review_for(0)
    assert review is not None
    assert review.unreviewed == 1
    review.accept(0)
    assert review.current_text == "Hello world"
    assert review.unreviewed == 0
    assert session.total_accepted == 1


def test_insert_difference_adds_spacing() -> None:
    session = ProofreadSession(
        parse_marked_text("## Page 1\n\nHello brave world\n"),
        {0: "Hello world"},
    )
    review = session.review_for(0)
    assert review is not None
    assert review.differences[0].kind == "insert"
    review.accept(0)
    assert review.current_text == "Hello brave world"


def test_delete_difference_removes_ocr_words() -> None:
    session = ProofreadSession(
        parse_marked_text("## Page 1\n\nHello world\n"),
        {0: "Hello extra world"},
    )
    review = session.review_for(0)
    assert review is not None
    assert review.differences[0].kind == "delete"
    review.accept(0)
    assert review.current_text == "Hello world"


def test_keep_marks_reviewed_but_keeps_ocr_text() -> None:
    session = ProofreadSession(
        parse_marked_text("## Page 1\n\nHello world\n"),
        {0: "Hello wurld"},
    )
    review = session.review_for(0)
    assert review is not None
    review.keep(0)
    assert review.current_text == "Hello wurld"
    assert review.unreviewed == 0
    assert session.total_kept == 1
    assert review.active_indices() == [0]  # kept stays navigable


def test_session_skips_pages_without_reference() -> None:
    session = ProofreadSession(
        parse_marked_text("## Page 2\n\nOnly page two\n"),
        {0: "OCR one", 1: "OCR two"},
    )
    assert session.missing_reference_pages == [1]
    assert session.review_for(0) is None
    assert session.review_for(1) is not None


def test_corrections_report_before_after_and_unreviewed() -> None:
    session = ProofreadSession(
        parse_marked_text("## Page 1\n\nHello world\n\n## Page 2\n\nSecond line\n"),
        {0: "Hello wurld", 1: "Second wrong"},
    )
    first = session.review_for(0)
    assert first is not None
    first.accept(0)
    report = render_corrections_report(
        session, source_name="scan.pdf", reference_name="ref.md"
    )
    assert "# Corrections Report" in report
    assert "## Page 1" in report
    assert "Before: 'wurld' -> After: 'world'" in report
    assert "- Unreviewed differences: 1" in report
    assert "- Accepted changes: 1" in report
