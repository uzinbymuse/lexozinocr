"""Export proofread rich HTML pages to Microsoft Word (.docx) with Pyidaungsu 12pt."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from .project import PageNumberingConfig, ProofreadProject, format_page_number

_ALIGN_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}

_FONT_SIZE_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*pt", re.IGNORECASE)


@dataclass
class _RunStyle:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    font_family: str | None = None
    font_size_pt: float | None = None


@dataclass
class _RunChunk:
    text: str
    style: _RunStyle
    is_break: bool = False


@dataclass
class _Block:
    kind: str  # "p", "h1", "h2", "h3", "ul_li", "ol_li"
    align: str | None = None
    runs: list[_RunChunk] | None = None

    def __post_init__(self) -> None:
        if self.runs is None:
            self.runs = []


def _parse_inline_css(style_attr: str | None) -> dict[str, str]:
    if not style_attr:
        return {}
    result: dict[str, str] = {}
    for part in style_attr.split(";"):
        if ":" not in part:
            continue
        key, val = part.split(":", 1)
        result[key.strip().lower()] = val.strip()
    return result


def _apply_css_to_run_style(base: _RunStyle, css: dict[str, str]) -> _RunStyle:
    style = replace(base)
    weight = css.get("font-weight", "").lower()
    if weight:
        if weight == "bold":
            style.bold = True
        elif weight == "normal":
            style.bold = False
        else:
            try:
                style.bold = int(weight) >= 600
            except ValueError:
                pass

    font_style = css.get("font-style", "").lower()
    if font_style == "italic":
        style.italic = True
    elif font_style == "normal":
        style.italic = False

    decoration = css.get("text-decoration", "").lower()
    if "underline" in decoration:
        style.underline = True
    elif decoration == "none":
        style.underline = False

    family = css.get("font-family", "")
    if family:
        # Take first font in comma-separated list, strip quotes
        first = family.split(",")[0].strip().strip("'\"")
        if first:
            style.font_family = first

    size_str = css.get("font-size", "")
    if size_str:
        m = _FONT_SIZE_RE.search(size_str)
        if m:
            try:
                style.font_size_pt = float(m.group(1))
            except ValueError:
                pass

    return style


class _QtHtmlBlockParser(HTMLParser):
    """Parse Qt QTextEdit HTML into structured blocks and styled runs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[_Block] = []
        self._in_head = False
        self._in_style = False
        self._style_stack: list[_RunStyle] = [_RunStyle()]
        self._list_stack: list[str] = []  # "ul" or "ol"
        self._current_block: _Block | None = None

    def _current_style(self) -> _RunStyle:
        return self._style_stack[-1]

    def _start_block(self, kind: str, attrs_dict: dict[str, str | None]) -> None:
        css = _parse_inline_css(attrs_dict.get("style"))
        align = (attrs_dict.get("align") or css.get("text-align") or "").lower() or None
        if align not in _ALIGN_MAP:
            align = None
        self._current_block = _Block(kind=kind, align=align)
        self.blocks.append(self._current_block)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attrs_dict = dict(attrs)
        if tag == "head":
            self._in_head = True
            return
        if tag == "style":
            self._in_style = True
            return
        if self._in_head or self._in_style:
            return

        css = _parse_inline_css(attrs_dict.get("style"))
        new_style = _apply_css_to_run_style(self._current_style(), css)

        if tag in {"b", "strong"}:
            new_style.bold = True
        elif tag in {"i", "em"}:
            new_style.italic = True
        elif tag == "u":
            new_style.underline = True

        self._style_stack.append(new_style)

        if tag in {"ul", "ol"}:
            self._list_stack.append(tag)
        elif tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6"}:
            kind = tag if tag in {"h1", "h2", "h3"} else "p"
            self._start_block(kind, attrs_dict)
        elif tag == "li":
            list_kind = self._list_stack[-1] if self._list_stack else "ul"
            self._start_block("ol_li" if list_kind == "ol" else "ul_li", attrs_dict)
        elif tag == "br":
            if self._current_block is None:
                self._start_block("p", {})
            assert self._current_block is not None and self._current_block.runs is not None
            self._current_block.runs.append(
                _RunChunk(text="", style=replace(new_style), is_break=True)
            )

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "head":
            self._in_head = False
            return
        if tag == "style":
            self._in_style = False
            return
        if self._in_head or self._in_style:
            return

        if tag in {"ul", "ol"} and self._list_stack:
            self._list_stack.pop()
        if tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"}:
            self._current_block = None

        if len(self._style_stack) > 1:
            self._style_stack.pop()

    def handle_data(self, data: str) -> None:
        if self._in_head or self._in_style:
            return
        if not data:
            return
        # Qt inserts structural newlines between tags; ignore pure whitespace outside blocks
        if self._current_block is None:
            if not data.strip():
                return
            self._start_block("p", {})

        # Collapse raw HTML source newlines inside text nodes into spaces unless meaningful
        cleaned = data.replace("\r\n", "\n").replace("\r", "\n")
        if cleaned == "\n":
            return
        cleaned = cleaned.replace("\n", "")
        if not cleaned:
            return

        assert self._current_block is not None and self._current_block.runs is not None
        self._current_block.runs.append(
            _RunChunk(text=cleaned, style=replace(self._current_style()))
        )


def _set_element_myanmar_font(rpr, font_name: str, font_size_pt: float) -> None:
    """Ensure ASCII, High-ANSI, EastAsia, and Complex Script (Myanmar) fonts & sizes match."""
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), font_name)
    rfonts.set(qn("w:cs"), font_name)

    half_points = str(int(round(font_size_pt * 2)))
    for tag in ("w:sz", "w:szCs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = OxmlElement(tag)
            rpr.append(el)
        el.set(qn("w:val"), half_points)


def _configure_document_styles(doc: Document, default_font: str, default_size_pt: float) -> None:
    """Configure Normal and Heading 1-3 styles to use Pyidaungsu with Complex Script support."""
    style_sizes = {
        "Normal": default_size_pt,
        "Heading 1": default_size_pt + 6,
        "Heading 2": default_size_pt + 4,
        "Heading 3": default_size_pt + 2,
    }
    for style_name, size_pt in style_sizes.items():
        if style_name not in doc.styles:
            continue
        style = doc.styles[style_name]
        style.font.name = default_font
        style.font.size = Pt(size_pt)
        rpr = style.element.get_or_add_rPr()
        _set_element_myanmar_font(rpr, default_font, size_pt)

    # Comfortable margins (1 inch) and clean paragraph spacing
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    normal_pf = doc.styles["Normal"].paragraph_format
    normal_pf.space_after = Pt(6)
    normal_pf.line_spacing = 1.25


def _parse_html_blocks(html_text: str) -> list[_Block]:
    parser = _QtHtmlBlockParser()
    parser.feed(html_text or "")
    parser.close()
    return parser.blocks


def _add_page_html_to_doc(
    doc: Document,
    html_text: str,
    *,
    default_font: str,
    default_size_pt: float,
) -> None:
    blocks = _parse_html_blocks(html_text)
    if not blocks:
        doc.add_paragraph("")
        return

    for block in blocks:
        runs = block.runs or []
        if block.kind == "h1":
            p = doc.add_heading(level=1)
            block_default_size = default_size_pt + 6
        elif block.kind == "h2":
            p = doc.add_heading(level=2)
            block_default_size = default_size_pt + 4
        elif block.kind == "h3":
            p = doc.add_heading(level=3)
            block_default_size = default_size_pt + 2
        elif block.kind == "ul_li":
            p = doc.add_paragraph(style="List Bullet")
            block_default_size = default_size_pt
        elif block.kind == "ol_li":
            p = doc.add_paragraph(style="List Number")
            block_default_size = default_size_pt
        else:
            p = doc.add_paragraph()
            block_default_size = default_size_pt

        if block.align and block.align in _ALIGN_MAP:
            p.alignment = _ALIGN_MAP[block.align]

        # Skip trailing single <br/> on an otherwise empty Qt paragraph
        if len(runs) == 1 and runs[0].is_break:
            continue

        for idx, chunk in enumerate(runs):
            if chunk.is_break:
                # Avoid stray trailing line break at the very end of a paragraph
                if idx < len(runs) - 1:
                    p.add_run().add_break()
                continue
            run = p.add_run(chunk.text)
            run.bold = chunk.style.bold or block.kind in {"h1", "h2", "h3"}
            run.italic = chunk.style.italic
            run.underline = chunk.style.underline

            font_name = chunk.style.font_family or default_font
            font_size = chunk.style.font_size_pt or block_default_size
            run.font.name = font_name
            run.font.size = Pt(font_size)
            _set_element_myanmar_font(run._r.get_or_add_rPr(), font_name, font_size)


def _apply_section_margins(section) -> None:
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)


def _unlink_section_hf(section) -> None:
    for hf in (
        section.header,
        section.footer,
        section.first_page_header,
        section.first_page_footer,
        section.even_page_header,
        section.even_page_footer,
    ):
        hf.is_linked_to_previous = False


def _clear_hf(hf) -> None:
    for p in hf.paragraphs:
        p.text = ""


def _set_section_start_page(section, start_num: int) -> None:
    sect_pr = section._sectPr
    pg_num = sect_pr.find(qn("w:pgNumType"))
    if pg_num is None:
        pg_num = OxmlElement("w:pgNumType")
        sect_pr.append(pg_num)
    pg_num.set(qn("w:start"), str(start_num))


def _write_static_page_num(
    hf,
    text: str,
    alignment: WD_ALIGN_PARAGRAPH,
    font_name: str,
    font_size_pt: float,
) -> None:
    p = hf.paragraphs[0] if hf.paragraphs else hf.add_paragraph()
    p.text = ""
    p.alignment = alignment
    run = p.add_run(text)
    run.font.name = font_name
    run.font.size = Pt(font_size_pt)
    _set_element_myanmar_font(run._r.get_or_add_rPr(), font_name, font_size_pt)


def _write_dynamic_page_field(
    hf,
    alignment: WD_ALIGN_PARAGRAPH,
    font_name: str,
    font_size_pt: float,
) -> None:
    """Insert a Word dynamic {PAGE} field with the configured font."""
    p = hf.paragraphs[0] if hf.paragraphs else hf.add_paragraph()
    p.text = ""
    p.alignment = alignment

    def _styled_run():
        r = p.add_run()
        r.font.name = font_name
        r.font.size = Pt(font_size_pt)
        _set_element_myanmar_font(r._r.get_or_add_rPr(), font_name, font_size_pt)
        return r

    r_begin = _styled_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = _styled_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    r_instr._r.append(instr)

    r_sep = _styled_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    r_end = _styled_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def _configure_static_myanmar_section(
    section,
    printed_num: int,
    *,
    hide: bool,
    position: str,
    font_name: str,
    font_size_pt: float,
) -> None:
    _apply_section_margins(section)
    _unlink_section_hf(section)
    section.different_first_page_header_footer = False
    _clear_hf(section.header)
    _clear_hf(section.footer)
    if hide or position == "none":
        return

    num_text = format_page_number(printed_num, "myanmar")
    is_header = position.startswith("header")
    target_hf = section.header if is_header else section.footer
    if position.endswith("outer"):
        align = (
            WD_ALIGN_PARAGRAPH.RIGHT
            if printed_num % 2 == 1
            else WD_ALIGN_PARAGRAPH.LEFT
        )
    else:
        align = WD_ALIGN_PARAGRAPH.CENTER
    _write_static_page_num(target_hf, num_text, align, font_name, font_size_pt)


def _configure_dynamic_arabic_section(
    doc: Document,
    section,
    start_num: int,
    *,
    hide_first_page: bool,
    position: str,
    font_name: str,
    font_size_pt: float,
) -> None:
    _apply_section_margins(section)
    _unlink_section_hf(section)
    _set_section_start_page(section, start_num)
    section.different_first_page_header_footer = hide_first_page

    for hf in (
        section.header,
        section.footer,
        section.first_page_header,
        section.first_page_footer,
        section.even_page_header,
        section.even_page_footer,
    ):
        _clear_hf(hf)

    if position == "none":
        return

    is_header = position.startswith("header")
    is_outer = position.endswith("outer")
    if is_outer:
        doc.settings.odd_and_even_pages_header_footer = True
        odd_hf = section.header if is_header else section.footer
        even_hf = section.even_page_header if is_header else section.even_page_footer
        _write_dynamic_page_field(
            odd_hf, WD_ALIGN_PARAGRAPH.RIGHT, font_name, font_size_pt
        )
        _write_dynamic_page_field(
            even_hf, WD_ALIGN_PARAGRAPH.LEFT, font_name, font_size_pt
        )
    else:
        target_hf = section.header if is_header else section.footer
        _write_dynamic_page_field(
            target_hf, WD_ALIGN_PARAGRAPH.CENTER, font_name, font_size_pt
        )


def export_project_to_docx(
    project: ProofreadProject,
    output_path: Path,
    *,
    default_font: str = "Pyidaungsu",
    default_size_pt: float = 12.0,
    page_breaks: bool = True,
    numbering: PageNumberingConfig | None = None,
) -> Path:
    """Export all non-excluded pages of a ProofreadProject to a formatted Word (.docx) file."""
    doc = Document()
    _configure_document_styles(doc, default_font, default_size_pt)

    num_cfg = numbering if numbering is not None else project.numbering
    use_numbering = num_cfg.enabled and num_cfg.position != "none"
    total = max(project.page_count, max(project.pages.keys(), default=0))
    printed_map = project.printed_numbers_by_slot(num_cfg)

    # Collect only active (non-excluded) pages in exact reading order
    active_entries: list[tuple[str, bool, int | None]] = []
    for slot in range(1, total + 1):
        state = project.pages.get(slot)
        if state is not None and state.excluded:
            continue
        html_text = state.html if state is not None else ""
        hide = state.hide_page_number if state is not None else False
        printed_num = printed_map.get(slot) if use_numbering else None
        active_entries.append((html_text, hide, printed_num))

    if not active_entries:
        doc.add_paragraph("")
    elif not use_numbering:
        for idx, (html_text, _hide, _printed) in enumerate(active_entries):
            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )
            if page_breaks and idx < len(active_entries) - 1:
                doc.add_page_break()
    elif num_cfg.style == "myanmar":
        # Myanmar numerals: guaranteed exact ၁, ၂, ၃... via clean per-page sections
        # from the first numbered page onward; front matter shares Section 0 (blank).
        for idx, (html_text, hide, printed_num) in enumerate(active_entries):
            if printed_num is not None:
                sec = doc.sections[0] if idx == 0 else doc.add_section(WD_SECTION.NEW_PAGE)
                _configure_static_myanmar_section(
                    sec,
                    printed_num,
                    hide=hide,
                    position=num_cfg.position,
                    font_name=default_font,
                    font_size_pt=default_size_pt,
                )

            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )

            # Front matter pages use normal page breaks unless the next page starts numbering
            if printed_num is None and page_breaks and idx < len(active_entries) - 1:
                next_printed = active_entries[idx + 1][2]
                if next_printed is None:
                    doc.add_page_break()
    else:
        # Arabic numerals: native Word {PAGE} field with smart grouped sections.
        # New section only at the first numbered page and at each chapter-start hidden page.
        first_numbered_idx = next(
            (i for i, entry in enumerate(active_entries) if entry[2] is not None),
            None,
        )
        for idx, (html_text, hide, printed_num) in enumerate(active_entries):
            if printed_num is not None:
                is_first_numbered = idx == first_numbered_idx
                if is_first_numbered or hide:
                    sec = (
                        doc.sections[0]
                        if idx == 0
                        else doc.add_section(WD_SECTION.NEW_PAGE)
                    )
                    _configure_dynamic_arabic_section(
                        doc,
                        sec,
                        printed_num,
                        hide_first_page=hide,
                        position=num_cfg.position,
                        font_name=default_font,
                        font_size_pt=default_size_pt,
                    )

            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )

            # Add normal page break unless the NEXT page starts a new section
            if page_breaks and idx < len(active_entries) - 1:
                _next_html, next_hide, next_printed = active_entries[idx + 1]
                next_starts_section = next_printed is not None and (
                    (idx + 1) == first_numbered_idx or next_hide
                )
                if not next_starts_section:
                    doc.add_page_break()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path
