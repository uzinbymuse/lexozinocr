"""Tests for the standalone Lexo Proofreader tool."""

from __future__ import annotations

from pathlib import Path

import fitz
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from tools.lexo_proofreader import project as project_mod
from tools.lexo_proofreader import style_presets as styles_mod
from tools.lexo_proofreader.docx_exporter import export_project_to_docx
from tools.lexo_proofreader.header_cleaner import (
    CleanRules,
    clean_page_html,
    is_page_number_line,
)
from tools.lexo_proofreader.parser import page_text_to_html, parse_docx_file, parse_ocr_text
from tools.lexo_proofreader.project import (
    PageNumberingConfig,
    PageState,
    ProofreadProject,
    load_recent_projects,
    remove_recent_project,
)


def test_parse_lexo_txt_markers() -> None:
    content = (
        "--- Page 1 ---\n"
        "မင်္ဂလာပါ။ ပထမစာမျက်နှာ။\n\n"
        "--- Page 2 ---\n"
        "ဒုတိယစာမျက်နှာ စာသား။\n"
    )
    parsed = parse_ocr_text(content, is_markdown=False)
    assert parsed.has_markers is True
    assert parsed.pages == {
        1: "မင်္ဂလာပါ။ ပထမစာမျက်နှာ။",
        2: "ဒုတိယစာမျက်နှာ စာသား။",
    }


def test_parse_lexo_markdown_with_frontmatter() -> None:
    content = (
        "---\n"
        'source: "book.pdf"\n'
        "page_count: 2\n"
        "---\n\n"
        "## Page 1\n\n"
        "# အခန်း (၁)\n\n"
        "**အရေးကြီးသော** စာပိုဒ်။\n\n"
        "## Page 2\n\n"
        "စာမျက်နှာ ၂\n"
    )
    parsed = parse_ocr_text(content, is_markdown=True)
    assert parsed.has_markers is True
    assert set(parsed.pages.keys()) == {1, 2}
    assert "# အခန်း (၁)" in parsed.pages[1]

    html = page_text_to_html(parsed.pages[1], is_markdown=True)
    assert "<h1" in html
    assert "<b>အရေးကြီးသော</b>" in html


def test_project_save_and_reload(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")
    proj = ProofreadProject(
        pdf_path=str(pdf_path),
        ocr_path=str(tmp_path / "sample.txt"),
        page_count=2,
        current_page=1,
        pages={
            1: PageState(html="<p>Page 1</p>", done=True),
            2: PageState(html="<p>Page 2</p>", done=False),
        },
    )
    saved_path = proj.save()
    assert saved_path.exists()

    reloaded = ProofreadProject.load(saved_path)
    assert reloaded.current_page == 1
    assert reloaded.done_count() == 1
    assert reloaded.pages[1].done is True
    assert reloaded.pages[2].html == "<p>Page 2</p>"


def test_docx_export_pyidaungsu_12_and_page_breaks(tmp_path: Path) -> None:
    qt_html_p1 = (
        '<!DOCTYPE HTML><html><head><style type="text/css">p{margin:0;}</style></head>'
        '<body style="font-family:\'Pyidaungsu\'; font-size:12pt;">'
        '<h1 align="center" style="font-weight:700;">အခန်း (၁)</h1>'
        '<p align="justify"><span style="font-weight:700;">ဗုဒ္ဓဘာသာ</span> '
        '<span style="font-style:italic; text-decoration: underline;">ကျမ်းစာ</span></p>'
        "</body></html>"
    )
    qt_html_p2 = (
        '<html><body><p style="font-family:\'Pyidaungsu\'; font-size:12pt;">'
        "ဒုတိယစာမျက်နှာ"
        "</p></body></html>"
    )

    proj = ProofreadProject(
        pdf_path=str(tmp_path / "book.pdf"),
        ocr_path=str(tmp_path / "book.txt"),
        page_count=2,
        pages={
            1: PageState(html=qt_html_p1, done=True),
            2: PageState(html=qt_html_p2, done=True),
        },
    )
    out_docx = tmp_path / "book_proofread.docx"
    export_project_to_docx(
        proj, out_docx, default_font="Pyidaungsu", default_size_pt=12.0, page_breaks=True
    )
    assert out_docx.exists()

    doc = Document(str(out_docx))
    # Verify Normal style has Pyidaungsu + w:cs + 12pt (24 half-points)
    normal_rpr = doc.styles["Normal"].element.rPr
    rfonts = normal_rpr.find(qn("w:rFonts"))
    assert rfonts.get(qn("w:cs")) == "Pyidaungsu"
    assert rfonts.get(qn("w:ascii")) == "Pyidaungsu"
    assert normal_rpr.find(qn("w:szCs")).get(qn("w:val")) == "24"

    # Verify heading, alignment, bold, italic, underline
    assert doc.paragraphs[0].text == "အခန်း (၁)"
    assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER

    body_p = doc.paragraphs[1]
    assert body_p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    bold_runs = [r for r in body_p.runs if r.bold and "ဗုဒ္ဓဘာသာ" in r.text]
    assert len(bold_runs) == 1
    italic_u_runs = [
        r for r in body_p.runs if r.italic and r.underline and "ကျမ်းစာ" in r.text
    ]
    assert len(italic_u_runs) == 1

    # Verify explicit page break between page 1 and page 2
    xml = doc.element.xml
    assert 'w:type="page"' in xml
    assert any("ဒုတိယစာမျက်နှာ" in p.text for p in doc.paragraphs)


def test_gui_smoke_offscreen(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from tools.lexo_proofreader.main_window import ProofreaderMainWindow

    app = QApplication.instance() or QApplication([])

    # Create a real 2-page PDF
    pdf_path = tmp_path / "demo.pdf"
    pdf = fitz.open()
    p1 = pdf.new_page()
    p1.insert_text((72, 72), "Page 1 PDF")
    p2 = pdf.new_page()
    p2.insert_text((72, 72), "Page 2 PDF")
    pdf.save(str(pdf_path))
    pdf.close()

    proj = ProofreadProject(
        pdf_path=str(pdf_path),
        ocr_path=str(tmp_path / "demo.txt"),
        page_count=2,
        pages={
            1: PageState(html=page_text_to_html("ပထမစာမျက်နှာ"), done=False),
            2: PageState(html=page_text_to_html("ဒုတိယစာမျက်နှာ"), done=False),
        },
        project_path=tmp_path / "demo.lexoproof.json",
    )

    win = ProofreaderMainWindow()
    win._load_project(proj)
    assert win.pdf_viewer.page_count == 2
    assert "ပထမစာမျက်နှာ" in win.editor.toPlainText()

    win.next_page()
    assert proj.current_page == 1
    assert "ဒုတိယစာမျက်နှာ" in win.editor.toPlainText()

    win.close_project()
    assert win.project is None
    assert win.editor.toPlainText() == ""

    win.close()
    app.processEvents()


def test_recent_projects_save_as_and_remove(tmp_path: Path, monkeypatch) -> None:
    state_file = tmp_path / "state.json"
    monkeypatch.setattr(project_mod, "_app_state_file", lambda: state_file)

    pdf_a = tmp_path / "book_a.pdf"
    pdf_a.write_bytes(b"%PDF-1.4")
    proj_a = ProofreadProject(
        pdf_path=str(pdf_a),
        ocr_path=str(tmp_path / "book_a.txt"),
        page_count=10,
        current_page=3,
        pages={1: PageState(html="<p>A</p>", done=True)},
    )
    path_a = proj_a.save(tmp_path / "custom_folder" / "book_a_v1.lexoproof.json")
    assert path_a.exists()

    # Save As a second project
    path_b = proj_a.save(tmp_path / "custom_folder" / "book_a_v2.lexoproof.json")
    assert path_b.exists()

    recent = load_recent_projects(only_existing=True)
    assert len(recent) == 2
    assert recent[0].name == "book_a_v2"
    assert recent[0].done_count == 1
    assert recent[0].current_page == 3
    assert recent[1].name == "book_a_v1"

    remove_recent_project(str(path_b.resolve()))
    recent_after = load_recent_projects(only_existing=True)
    assert len(recent_after) == 1
    assert recent_after[0].name == "book_a_v1"


def test_docx_myanmar_page_numbering_with_offset_and_chapter_hide(tmp_path: Path) -> None:
    # 5-page PDF: pages 1-2 front matter (blank), page 3 = printed 1 (hidden chapter start),
    # page 4 = printed 2 (shown), page 5 = printed 3 (shown)
    cfg = PageNumberingConfig(
        enabled=True,
        start_pdf_page=3,
        start_number=1,
        style="myanmar",
        position="header_outer",
    )
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "book.pdf"),
        ocr_path=str(tmp_path / "book.txt"),
        page_count=5,
        numbering=cfg,
        pages={
            1: PageState(html="<p>Cover</p>"),
            2: PageState(html="<p>TOC</p>"),
            3: PageState(html="<p>Chapter 1</p>", hide_page_number=True),
            4: PageState(html="<p>Body 2</p>"),
            5: PageState(html="<p>Body 3</p>"),
        },
    )
    saved = proj.save(tmp_path / "book.lexoproof.json")
    reloaded = ProofreadProject.load(saved)
    assert reloaded.numbering.start_pdf_page == 3
    assert reloaded.pages[3].hide_page_number is True
    assert reloaded.numbering.formatted_for(2) is None
    assert reloaded.numbering.formatted_for(3) == "၁"
    assert reloaded.numbering.formatted_for(4) == "၂"

    out_docx = tmp_path / "book_myanmar_nums.docx"
    export_project_to_docx(reloaded, out_docx, page_breaks=True)

    doc = Document(str(out_docx))
    # Section 0: front matter (pages 1-2) -> blank header
    # Section 1: page 3 (printed 1, hidden) -> blank header
    # Section 2: page 4 (printed 2, even) -> "၂" left-aligned
    # Section 3: page 5 (printed 3, odd) -> "၃" right-aligned
    assert len(doc.sections) == 4
    assert doc.sections[0].header.paragraphs[0].text == ""
    assert doc.sections[1].header.paragraphs[0].text == ""
    assert doc.sections[2].header.paragraphs[0].text == "၂"
    assert doc.sections[2].header.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert doc.sections[3].header.paragraphs[0].text == "၃"
    assert doc.sections[3].header.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT


def test_docx_arabic_page_numbering_dynamic_field_and_hide(tmp_path: Path) -> None:
    cfg = PageNumberingConfig(
        enabled=True,
        start_pdf_page=2,
        start_number=1,
        style="arabic",
        position="footer_center",
    )
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "arabic.pdf"),
        ocr_path=str(tmp_path / "arabic.txt"),
        page_count=4,
        numbering=cfg,
        pages={
            1: PageState(html="<p>Cover</p>"),
            2: PageState(html="<p>Chapter 1</p>", hide_page_number=True),
            3: PageState(html="<p>Body 2</p>"),
            4: PageState(html="<p>Body 3</p>"),
        },
    )
    out_docx = tmp_path / "arabic_nums.docx"
    export_project_to_docx(proj, out_docx, page_breaks=True)

    doc = Document(str(out_docx))
    # Section 0: cover (blank); Section 1: pages 2-4 with different_first_page=True & start=1
    assert len(doc.sections) == 2
    sec1 = doc.sections[1]
    assert sec1.different_first_page_header_footer is True
    assert sec1._sectPr.find(qn("w:pgNumType")).get(qn("w:start")) == "1"
    assert "PAGE" in sec1.footer.paragraphs[0]._p.xml
    assert sec1.first_page_footer.paragraphs[0].text == ""


def test_skip_duplicate_and_insert_missing_page_with_image(tmp_path: Path) -> None:
    # Start with 4 PDF pages:
    # PDF 1 = cover, PDF 2 = printed 1, PDF 3 = duplicate of printed 1 (SKIP!), PDF 4 = printed 3
    # We skip PDF 3 AND insert a missing page (printed 2) with an attached phone photo before PDF 4!
    cfg = PageNumberingConfig(
        enabled=True,
        start_pdf_page=2,
        start_number=1,
        style="myanmar",
        position="header_center",
    )
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "scan.pdf"),
        ocr_path=str(tmp_path / "scan.txt"),
        page_count=4,
        numbering=cfg,
        pages={
            1: PageState(html="<p>Cover</p>", pdf_page=1),
            2: PageState(html="<p>Printed 1</p>", pdf_page=2),
            3: PageState(html="<p>Duplicate 1</p>", pdf_page=3, excluded=True),
            4: PageState(html="<p>Printed 3</p>", pdf_page=4),
        },
    )
    # Insert missing page after slot 3 (index 3, right before PDF 4)
    photo_path = tmp_path / "missing_p2.jpg"
    photo_path.write_bytes(b"fake-jpg")
    new_idx = proj.insert_page(
        3, html="<p>Missing Printed 2</p>", image_path=str(photo_path)
    )
    assert new_idx == 3
    assert proj.page_count == 5
    assert proj.pages[4].is_inserted is True
    assert proj.pages[4].image_path == str(photo_path)
    assert proj.pages[5].pdf_page == 4

    # Verify printed page numbers:
    # slot 1 (cover) -> None, slot 2 (PDF 2) -> ၁, slot 3 (skipped) -> None,
    # slot 4 (inserted) -> ၂, slot 5 (PDF 4) -> ၃
    assert proj.formatted_number_for_slot(0) is None
    assert proj.formatted_number_for_slot(1) == "၁"
    assert proj.formatted_number_for_slot(2) is None
    assert proj.formatted_number_for_slot(3) == "၂"
    assert proj.formatted_number_for_slot(4) == "၃"

    # Save & reload preserves inserted page, photo path, and excluded flag
    saved = proj.save(tmp_path / "scan.lexoproof.json")
    reloaded = ProofreadProject.load(saved)
    assert reloaded.pages[3].excluded is True
    assert reloaded.pages[4].is_inserted is True
    assert reloaded.pages[4].image_path == str(photo_path)
    assert reloaded.pages[5].pdf_page == 4

    # Export to Word: Duplicate 1 must be omitted; Printed 1 (၁), Missing 2 (၂), Printed 3 (၃)
    out_docx = tmp_path / "scan_fixed.docx"
    export_project_to_docx(reloaded, out_docx, page_breaks=True)
    doc = Document(str(out_docx))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Duplicate 1" not in full_text
    assert "Printed 1" in full_text
    assert "Missing Printed 2" in full_text
    assert "Printed 3" in full_text

    # 4 sections: Cover (blank), Printed 1 (၁), Missing 2 (၂), Printed 3 (၃)
    assert len(doc.sections) == 4
    assert doc.sections[0].header.paragraphs[0].text == ""
    assert doc.sections[1].header.paragraphs[0].text == "၁"
    assert doc.sections[2].header.paragraphs[0].text == "၂"
    assert doc.sections[3].header.paragraphs[0].text == "၃"

    # Delete inserted page restores 4 slots cleanly
    assert reloaded.delete_inserted_page(3) is True
    assert reloaded.page_count == 4
    assert reloaded.pages[4].pdf_page == 4

    # Delete the duplicate PDF page (slot 3, index 2) completely from the project
    assert reloaded.delete_page(2) is True
    assert reloaded.page_count == 3
    assert reloaded.pages[3].pdf_page == 4
    assert reloaded.formatted_number_for_slot(1) == "၁"
    assert reloaded.formatted_number_for_slot(2) == "၂"


def test_clean_headers_and_page_numbers_safely(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication

    _ = QApplication.instance() or QApplication([])

    assert is_page_number_line("၂၀") is True
    assert is_page_number_line("၂ဝ") is True  # OCR ဝ for ၀
    assert is_page_number_line("- 125 -") is True
    assert is_page_number_line("ဝ") is False  # lone letter ဝ should not be deleted
    assert is_page_number_line("ရူပသိဒ္ဓိဂဏ္ဌိ") is False

    # Case 1: soft <br/> breaks inside first paragraph + body sentence mentioning header phrase
    html_br = (
        "<p>၂၀<br/>ရူပသိဒ္ဓိဂဏ္ဌိ<br/>"
        "<b>ပထမစာပိုဒ်</b> ဖြစ်သည်။ ဤကျမ်းသည် ရူပသိဒ္ဓိဂဏ္ဌိ ကျမ်းဖြစ်၏။</p>"
        "<p>ဒုတိယစာပိုဒ်။</p>"
        "<p>၂၀</p>"
    )
    rules = CleanRules(
        header_phrases=["ရူပသိဒ္ဓိဂဏ္ဌိ"],
        remove_top_page_numbers=True,
        remove_bottom_page_numbers=True,
        allow_combined_num_header=True,
    )
    cleaned, removed = clean_page_html(html_br, rules)
    assert removed == ["၂၀", "ရူပသိဒ္ဓိဂဏ္ဌိ", "၂၀"]

    doc = QTextDocument()
    doc.setHtml(cleaned)
    plain = doc.toPlainText()
    assert "ပထမစာပိုဒ်" in plain
    # Body occurrence of ရူပသိဒ္ဓိဂဏ္ဌိ MUST remain intact!
    assert "ဤကျမ်းသည် ရူပသိဒ္ဓိဂဏ္ဌိ ကျမ်းဖြစ်၏။" in plain
    assert "ဒုတိယစာပိုဒ်။" in plain
    assert not plain.strip().startswith("၂၀")
    assert not plain.strip().endswith("၂၀")

    # Case 2: combined line "၂၁ ရူပသိဒ္ဓိဂဏ္ဌိ"
    html_combined = "<p>၂၁ ရူပသိဒ္ဓိဂဏ္ဌိ</p><p>စာကိုယ်စာသား။</p>"
    cleaned2, removed2 = clean_page_html(html_combined, rules)
    assert removed2 == ["၂၁ ရူပသိဒ္ဓိဂဏ္ဌိ"]
    doc2 = QTextDocument()
    doc2.setHtml(cleaned2)
    assert doc2.toPlainText().strip() == "စာကိုယ်စာသား။"


def test_style_presets_save_load_and_apply(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    styles_file = tmp_path / "styles.json"
    monkeypatch.setattr(styles_mod, "_styles_file", lambda: styles_file)

    # Defaults load cleanly
    defaults = styles_mod.load_style_presets()
    assert len(defaults) >= 4

    custom = styles_mod.StylePreset(
        name="သုတ်နက်",
        heading_level=2,
        font_family="Pyidaungsu",
        font_size_pt=14.0,
        bold=True,
        italic=False,
        underline=False,
        alignment="center",
    )
    styles_mod.save_style_presets([custom])
    reloaded = styles_mod.load_style_presets()
    assert len(reloaded) == 1
    assert reloaded[0].name == "သုတ်နက်"
    assert reloaded[0].heading_level == 2
    assert reloaded[0].alignment == "center"

    # Apply preset inside ProofreaderMainWindow and verify formatting
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from tools.lexo_proofreader.main_window import ProofreaderMainWindow

    app = QApplication.instance() or QApplication([])
    pdf_path = tmp_path / "s.pdf"
    pdf = fitz.open()
    pdf.new_page()
    pdf.save(str(pdf_path))
    pdf.close()

    proj = ProofreadProject(
        pdf_path=str(pdf_path),
        ocr_path=str(tmp_path / "s.txt"),
        page_count=1,
        pages={1: PageState(html=page_text_to_html("၁။ အတ္ထော အက္ခရသညာတော"), pdf_page=1)},
        project_path=tmp_path / "s.lexoproof.json",
    )
    win = ProofreaderMainWindow()
    win._load_project(proj)
    win.apply_style_preset(custom)

    assert win.editor.textCursor().blockFormat().headingLevel() == 2
    assert win.editor.alignment() & Qt.AlignmentFlag.AlignHCenter
    assert win.editor.currentCharFormat().fontPointSize() == 14.0

    # Regression test: selecting 1 line inside an existing <br/>-joined paragraph
    # must style ONLY that selected line without changing surrounding lines!
    from PySide6.QtGui import QTextCursor

    win.editor.setHtml(
        "<p>သညာဝိဓာန အခန်း<br/>၁။ အတ္ထော အက္ခရသညာတော<br/>အနုသန္ဓေ စာပိုဒ်။</p>"
    )
    full = win.editor.toPlainText()
    target_line = "၁။ အတ္ထော အက္ခရသညာတော"
    start_idx = full.index(target_line)
    cur = win.editor.textCursor()
    cur.setPosition(start_idx)
    cur.setPosition(start_idx + len(target_line), QTextCursor.MoveMode.KeepAnchor)
    win.editor.setTextCursor(cur)

    win.apply_style_preset(custom)

    doc = win.editor.document()
    b0 = doc.findBlockByNumber(0)
    b1 = doc.findBlockByNumber(1)
    b2 = doc.findBlockByNumber(2)
    assert b0.text() == "သညာဝိဓာန အခန်း"
    assert b0.blockFormat().headingLevel() == 0
    assert b1.text() == target_line
    assert b1.blockFormat().headingLevel() == 2
    assert bool(b1.blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter)
    assert b2.text() == "အနုသန္ဓေ စာပိုဒ်။"
    assert b2.blockFormat().headingLevel() == 0

    win.close()
    app.processEvents()


def test_chapter_running_headers_and_in_app_guide(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from tools.lexo_proofreader.guide_dialog import InAppGuideDialog, load_guide_markdown

    # Verify In-App Guide loads Burmese README cleanly
    md = load_guide_markdown()
    assert "Lexo Proofreader" in md
    assert "အခန်းခေါင်းစီး" in md
    _ = QApplication.instance() or QApplication([])
    guide_dlg = InAppGuideDialog()
    assert "Lexo Proofreader" in guide_dlg.browser.toPlainText()
    guide_dlg.close()

    # Verify Chapter Running Headers in Word (.docx) export:
    # Page 1: Cover (no chapter, no num)
    # Page 2: Chapter 1 start ("သညာဝိဓာန အခန်း"), printed 1, hidden header/num
    # Page 3: Chapter 1 body, printed 2 (even -> "၂\tသညာဝိဓာန အခန်း")
    # Page 4: Chapter 2 start ("သန္ဓိကဏ္ဍ"), printed 3, shown (odd -> "\tသန္ဓိကဏ္ဍ\t၃")
    cfg = PageNumberingConfig(
        enabled=True,
        start_pdf_page=2,
        start_number=1,
        style="myanmar",
        position="header_outer",
    )
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "ch.pdf"),
        ocr_path=str(tmp_path / "ch.txt"),
        page_count=4,
        numbering=cfg,
        pages={
            1: PageState(html="<p>Cover</p>", pdf_page=1),
            2: PageState(
                html="<p>Ch 1 Start</p>",
                pdf_page=2,
                chapter_title="သညာဝိဓာန အခန်း",
                hide_page_number=True,
            ),
            3: PageState(html="<p>Ch 1 Body</p>", pdf_page=3),
            4: PageState(
                html="<p>Ch 2 Start</p>",
                pdf_page=4,
                chapter_title="သန္ဓိကဏ္ဍ",
                hide_page_number=False,
            ),
        },
    )
    saved = proj.save(tmp_path / "ch.lexoproof.json")
    reloaded = ProofreadProject.load(saved)
    assert reloaded.chapters() == [(2, "သညာဝိဓာန အခန်း"), (4, "သန္ဓိကဏ္ဍ")]
    assert reloaded.active_chapter_by_slot() == {
        1: "",
        2: "သညာဝိဓာန အခန်း",
        3: "သညာဝိဓာန အခန်း",
        4: "သန္ဓိကဏ္ဍ",
    }

    out_docx = tmp_path / "ch_headers.docx"
    export_project_to_docx(reloaded, out_docx, page_breaks=True)
    doc = Document(str(out_docx))
    assert len(doc.sections) == 4
    assert doc.sections[0].header.paragraphs[0].text == ""
    assert doc.sections[1].header.paragraphs[0].text == ""  # Chapter 1 start hidden
    assert doc.sections[2].header.paragraphs[0].text == "၂\tသညာဝိဓာန အခန်း"
    assert doc.sections[3].header.paragraphs[0].text == "\tသန္ဓိကဏ္ဍ\t၃"


def test_paragraph_book_typesetting_export(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from docx.shared import Pt
    from PySide6.QtWidgets import QApplication
    from tools.lexo_proofreader.main_window import ProofreaderMainWindow

    app = QApplication.instance() or QApplication([])
    pdf_path = tmp_path / "book_para.pdf"
    pdf = fitz.open()
    pdf.new_page()
    pdf.save(str(pdf_path))
    pdf.close()

    proj = ProofreadProject(
        pdf_path=str(pdf_path),
        ocr_path=str(tmp_path / "book_para.txt"),
        page_count=1,
        pages={1: PageState(html=page_text_to_html("စာပိုဒ်အစ စမ်းသပ်စာသား။"), pdf_page=1)},
        project_path=tmp_path / "book_para.lexoproof.json",
    )
    win = ProofreaderMainWindow()
    win._load_project(proj)

    book_body = styles_mod.StylePreset(
        name="စာပိုဒ်အစ (1-Tab)",
        heading_level=0,
        font_family="Pyidaungsu",
        font_size_pt=12.0,
        alignment="justify",
        first_line_indent_pt=36.0,
        left_indent_pt=18.0,
        right_indent_pt=12.0,
        line_spacing=1.35,
        space_before_pt=4.0,
        space_after_pt=8.0,
    )
    win.apply_style_preset(book_body)
    proj.pages[1].html = win.editor.toHtml()
    win.close()
    app.processEvents()

    out_docx = tmp_path / "book_para.docx"
    export_project_to_docx(proj, out_docx, page_breaks=False)

    doc = Document(str(out_docx))
    pf = doc.paragraphs[0].paragraph_format
    assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert pf.widow_control is True
    assert pf.first_line_indent == Pt(36.0)
    assert pf.left_indent == Pt(18.0)
    assert pf.right_indent == Pt(12.0)
    assert pf.space_before == Pt(4.0)
    assert pf.space_after == Pt(8.0)
    assert pf.line_spacing == 1.35


def test_parse_docx_import_preserves_pages_and_formatting(tmp_path: Path) -> None:
    from docx.shared import Pt

    # Build a 3-page Word document using both an explicit page break and a section break
    doc = Document()
    h = doc.add_heading("အခန်း (၁)", level=1)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER

    p1 = doc.add_paragraph()
    p1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p1.paragraph_format.first_line_indent = Pt(36.0)
    r1 = p1.add_run("အရေးကြီးသော ")
    r1.bold = True
    r2 = p1.add_run("စာပိုဒ်")
    r2.italic = True
    r2.underline = True

    doc.add_page_break()
    doc.add_paragraph("ဒုတိယစာမျက်နှာ စာသား။")

    from docx.enum.section import WD_SECTION

    doc.add_section(WD_SECTION.NEW_PAGE)
    doc.add_paragraph("တတိယစာမျက်နှာ စာသား။")

    docx_path = tmp_path / "book_input.docx"
    doc.save(str(docx_path))

    parsed = parse_docx_file(docx_path)
    assert parsed.has_page_breaks is True
    assert set(parsed.pages_html.keys()) == {1, 2, 3}
    assert "<h1" in parsed.pages_html[1]
    assert "<b>အရေးကြီးသော </b>" in parsed.pages_html[1]
    assert "<i><u>စာပိုဒ်</u></i>" in parsed.pages_html[1]
    assert "text-indent:36px" in parsed.pages_html[1]
    assert "ဒုတိယစာမျက်နှာ စာသား။" in parsed.pages_html[2]
    assert "တတိယစာမျက်နှာ စာသား။" in parsed.pages_html[3]


def test_shift_text_up_and_down_keeps_pdf_pages_fixed(tmp_path: Path) -> None:
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "sync.pdf"),
        ocr_path=str(tmp_path / "sync.docx"),
        page_count=3,
        pages={
            1: PageState(html="<p>Text 1</p>", pdf_page=1),
            2: PageState(html="<p>Extra Junk</p>", pdf_page=2),
            3: PageState(html="<p>Real Text 2</p>", pdf_page=3),
        },
    )
    # Delete text on Page 2 and pull Page 3's text up onto PDF Page 2
    shifted = proj.shift_text_up(1, blank_html="<p><br/></p>")
    assert shifted == 1
    assert proj.pages[1].pdf_page == 1
    assert proj.pages[2].pdf_page == 2
    assert proj.pages[3].pdf_page == 3
    assert proj.pages[1].html == "<p>Text 1</p>"
    assert proj.pages[2].html == "<p>Real Text 2</p>"
    assert proj.pages[3].html == "<p><br/></p>"

    # Now push text down at Page 2 (inserts blank text at Page 2, moves Real Text 2 to Page 3)
    shifted_down = proj.shift_text_down(1, blank_html="<p><br/></p>")
    assert shifted_down == 1
    assert proj.page_count == 3
    assert proj.pages[2].html == "<p><br/></p>"
    assert proj.pages[3].html == "<p>Real Text 2</p>"


def test_docx_table_import_and_export_roundtrip(tmp_path: Path) -> None:
    # Build a Word document containing a heading + 2-column TOC table (like မာတိကာ)
    doc = Document()
    doc.add_heading("မာတိကာ", level=1)
    tbl = doc.add_table(rows=2, cols=2)
    r0 = tbl.cell(0, 0).paragraphs[0].add_run("အပစ္စတဒ္ဓိတ်ခဏ်း")
    r0.bold = True
    tbl.cell(0, 1).paragraphs[0].text = "၁"
    tbl.cell(1, 0).paragraphs[0].text = "တဒ္ဓိတပုဒ်၏ ဝိဂ္ဂဟ အဓိပ္ပာယ်"
    tbl.cell(1, 1).paragraphs[0].text = "၄"

    in_docx = tmp_path / "toc_table.docx"
    doc.save(str(in_docx))

    parsed = parse_docx_file(in_docx)
    html_p1 = parsed.pages_html[1]
    assert "<table" in html_p1
    assert "အပစ္စတဒ္ဓိတ်ခဏ်း" in html_p1
    assert "တဒ္ဓိတပုဒ်၏ ဝိဂ္ဂဟ အဓိပ္ပာယ်" in html_p1

    # Export back to Word and verify the table survives intact!
    proj = ProofreadProject(
        pdf_path=str(tmp_path / "toc.pdf"),
        ocr_path=str(in_docx),
        page_count=1,
        pages={1: PageState(html=html_p1, pdf_page=1)},
    )
    out_docx = tmp_path / "toc_out.docx"
    export_project_to_docx(proj, out_docx, page_breaks=False)

    out_doc = Document(str(out_docx))
    assert len(out_doc.tables) == 1
    out_tbl = out_doc.tables[0]
    assert len(out_tbl.rows) == 2
    assert len(out_tbl.columns) == 2
    assert out_tbl.cell(0, 0).text.strip() == "အပစ္စတဒ္ဓိတ်ခဏ်း"
    assert out_tbl.cell(0, 1).text.strip() == "၁"
    assert out_tbl.cell(1, 0).text.strip() == "တဒ္ဓိတပုဒ်၏ ဝိဂ္ဂဟ အဓိပ္ပာယ်"
    assert out_tbl.cell(1, 1).text.strip() == "၄"
    assert out_tbl.cell(0, 0).paragraphs[0].runs[0].bold is True
