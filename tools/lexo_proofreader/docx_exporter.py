"""Export proofread rich HTML pages to Microsoft Word (.docx) with Pyidaungsu 12pt."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.opc.packuri import PackURI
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
_CSS_LEN_RE = re.compile(r"(-?[0-9]+(?:\.[0-9]+)?)\s*(pt|px|in)?", re.IGNORECASE)
_CSS_PCT_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*%")


def _parse_css_length_pt(value: str | None) -> float | None:
    if not value:
        return None
    m = _CSS_LEN_RE.match(value.strip())
    if not m:
        return None
    num = float(m.group(1))
    unit = (m.group(2) or "pt").lower()
    if unit == "in":
        return num * 72.0
    # Qt serializes QTextBlockFormat margins/textIndent as px with the exact numeric value set
    return num


def _parse_css_line_height(value: str | None) -> float | None:
    if not value:
        return None
    val = value.strip()
    m_pct = _CSS_PCT_RE.match(val)
    if m_pct:
        return max(0.8, min(3.0, float(m_pct.group(1)) / 100.0))
    try:
        num = float(val)
        return max(0.8, min(3.0, num))
    except ValueError:
        return None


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
    kind: str  # "p", "h1", "h2", "h3", "ul_li", "ol_li", "table"
    align: str | None = None
    first_line_indent_pt: float | None = None
    left_indent_pt: float | None = None
    right_indent_pt: float | None = None
    space_before_pt: float | None = None
    space_after_pt: float | None = None
    line_spacing: float | None = None
    runs: list[_RunChunk] | None = None
    table_rows: list[list[list[_Block]]] | None = None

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
        # Table parsing state
        self._current_table: _Block | None = None
        self._current_row: list[list[_Block]] | None = None
        self._current_cell: list[_Block] | None = None

    def _current_style(self) -> _RunStyle:
        return self._style_stack[-1]

    def _start_block(self, kind: str, attrs_dict: dict[str, str | None]) -> None:
        css = _parse_inline_css(attrs_dict.get("style"))
        align = (attrs_dict.get("align") or css.get("text-align") or "").lower() or None
        if align not in _ALIGN_MAP:
            align = None
        first_indent = _parse_css_length_pt(css.get("text-indent"))
        left_indent = _parse_css_length_pt(css.get("margin-left"))
        right_indent = _parse_css_length_pt(css.get("margin-right"))
        space_before = _parse_css_length_pt(css.get("margin-top"))
        space_after = _parse_css_length_pt(css.get("margin-bottom"))
        line_spacing = _parse_css_line_height(css.get("line-height"))
        self._current_block = _Block(
            kind=kind,
            align=align,
            first_line_indent_pt=first_indent if first_indent and first_indent > 0 else None,
            left_indent_pt=left_indent if left_indent and left_indent > 0 else None,
            right_indent_pt=right_indent if right_indent and right_indent > 0 else None,
            space_before_pt=space_before if space_before is not None and space_before > 0 else None,
            space_after_pt=space_after if space_after is not None and space_after > 0 else None,
            line_spacing=line_spacing,
        )
        if self._current_cell is not None:
            self._current_cell.append(self._current_block)
        else:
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

        if tag == "table":
            self._current_block = None
            self._current_table = _Block(kind="table", table_rows=[])
            self.blocks.append(self._current_table)
        elif tag == "tr" and self._current_table is not None:
            self._current_row = []
            assert self._current_table.table_rows is not None
            self._current_table.table_rows.append(self._current_row)
        elif tag in {"td", "th"} and self._current_row is not None:
            self._current_cell = []
            self._current_row.append(self._current_cell)
            self._current_block = None
        elif tag in {"ul", "ol"}:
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

        if tag == "table":
            self._current_table = None
            self._current_row = None
            self._current_cell = None
            self._current_block = None
        elif tag == "tr":
            self._current_row = None
            self._current_cell = None
            self._current_block = None
        elif tag in {"td", "th"}:
            self._current_cell = None
            self._current_block = None
        elif tag in {"ul", "ol"} and self._list_stack:
            self._list_stack.pop()
        elif tag in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"}:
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
    normal_pf.widow_control = True

    for heading_name in ("Heading 1", "Heading 2", "Heading 3"):
        if heading_name in doc.styles:
            hpf = doc.styles[heading_name].paragraph_format
            hpf.keep_with_next = True
            hpf.widow_control = True


def _parse_html_blocks(html_text: str) -> list[_Block]:
    parser = _QtHtmlBlockParser()
    parser.feed(html_text or "")
    parser.close()
    return parser.blocks


def _populate_paragraph_from_block(
    p,
    block: _Block,
    *,
    default_font: str,
    default_size_pt: float,
    block_default_size: float,
) -> None:
    runs = block.runs or []
    if block.align and block.align in _ALIGN_MAP:
        p.alignment = _ALIGN_MAP[block.align]

    pf = p.paragraph_format
    pf.widow_control = True
    if block.kind in {"h1", "h2", "h3"}:
        pf.keep_with_next = True
    if block.first_line_indent_pt is not None:
        pf.first_line_indent = Pt(block.first_line_indent_pt)
    if block.left_indent_pt is not None:
        pf.left_indent = Pt(block.left_indent_pt)
    if block.right_indent_pt is not None:
        pf.right_indent = Pt(block.right_indent_pt)
    if block.space_before_pt is not None:
        pf.space_before = Pt(block.space_before_pt)
    if block.space_after_pt is not None:
        pf.space_after = Pt(block.space_after_pt)
    if block.line_spacing is not None:
        pf.line_spacing = block.line_spacing

    if len(runs) == 1 and runs[0].is_break:
        return

    for idx, chunk in enumerate(runs):
        if chunk.is_break:
            if idx < len(runs) - 1:
                p.add_run().add_break()
            continue
        run = p.add_run(chunk.text)
        run.bold = chunk.style.bold or block.kind in {"h1", "h2", "h3"}
        run.italic = chunk.style.italic
        run.underline = chunk.style.underline

        font_name = chunk.style.font_family or default_font
        font_size = chunk.style.font_size_pt or block_default_size
        if font_name != default_font or font_size != block_default_size:
            run.font.name = font_name
            run.font.size = Pt(font_size)
            _set_element_myanmar_font(run._r.get_or_add_rPr(), font_name, font_size)


def _add_table_block_to_doc(
    doc: Document,
    block: _Block,
    *,
    default_font: str,
    default_size_pt: float,
) -> None:
    rows = [r for r in (block.table_rows or []) if r]
    if not rows:
        return
    num_cols = max(len(r) for r in rows)
    if num_cols <= 0:
        return
    tbl = doc.add_table(rows=len(rows), cols=num_cols)
    tbl.autofit = True
    for r_idx, row_cells in enumerate(rows):
        for c_idx, cell_blocks in enumerate(row_cells):
            cell = tbl.cell(r_idx, c_idx)
            if not cell_blocks:
                cell.paragraphs[0].text = ""
                continue
            for b_idx, cb in enumerate(cell_blocks):
                p = cell.paragraphs[0] if b_idx == 0 else cell.add_paragraph()
                if b_idx == 0:
                    p.clear()
                _populate_paragraph_from_block(
                    p,
                    cb,
                    default_font=default_font,
                    default_size_pt=default_size_pt,
                    block_default_size=default_size_pt,
                )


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
        if block.kind == "table":
            _add_table_block_to_doc(
                doc,
                block,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )
            continue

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

        _populate_paragraph_from_block(
            p,
            block,
            default_font=default_font,
            default_size_pt=default_size_pt,
            block_default_size=block_default_size,
        )


def _apply_section_margins(section) -> None:
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)


def _unlink_section_hf(
    section,
    *,
    header: bool = True,
    footer: bool = False,
    first_page: bool = False,
    even_page: bool = False,
) -> None:
    """Unlink ONLY the header/footer parts actually used (avoids creating 6x XML parts)."""
    if header:
        section.header.is_linked_to_previous = False
    if footer:
        section.footer.is_linked_to_previous = False
    if first_page:
        if header:
            section.first_page_header.is_linked_to_previous = False
        if footer:
            section.first_page_footer.is_linked_to_previous = False
    if even_page:
        if header:
            section.even_page_header.is_linked_to_previous = False
        if footer:
            section.even_page_footer.is_linked_to_previous = False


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


def _add_header_tab_stops(p) -> None:
    """Configure center (3.25 in) and right (6.5 in) tab stops for 1-inch margin pages."""
    p.paragraph_format.tab_stops.add_tab_stop(Inches(3.25), WD_TAB_ALIGNMENT.CENTER)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT)


def _append_page_field_runs(p, font_name: str, font_size_pt: float) -> None:
    """Append styled {PAGE} field runs to an existing paragraph."""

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


def _write_dynamic_page_field(
    hf,
    alignment: WD_ALIGN_PARAGRAPH,
    font_name: str,
    font_size_pt: float,
    *,
    chapter_title: str = "",
    outer_side: str = "",  # "left", "right", or ""
) -> None:
    """Insert a Word dynamic {PAGE} field (optionally paired with a centered chapter header)."""
    p = hf.paragraphs[0] if hf.paragraphs else hf.add_paragraph()
    p.text = ""

    def _add_text(text: str) -> None:
        r = p.add_run(text)
        r.font.name = font_name
        r.font.size = Pt(font_size_pt)
        _set_element_myanmar_font(r._r.get_or_add_rPr(), font_name, font_size_pt)

    if chapter_title and outer_side == "left":
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _add_header_tab_stops(p)
        _append_page_field_runs(p, font_name, font_size_pt)
        _add_text(f"\t{chapter_title}")
        return

    if chapter_title and outer_side == "right":
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _add_header_tab_stops(p)
        _add_text(f"\t{chapter_title}\t")
        _append_page_field_runs(p, font_name, font_size_pt)
        return

    p.alignment = alignment
    if chapter_title:
        _add_text(f"{chapter_title}  —  ")
    _append_page_field_runs(p, font_name, font_size_pt)


def _configure_static_myanmar_section(
    section,
    printed_num: int | None,
    *,
    hide: bool,
    position: str,
    font_name: str,
    font_size_pt: float,
    chapter_title: str = "",
) -> None:
    _apply_section_margins(section)
    section.different_first_page_header_footer = False

    show_num = printed_num is not None and position != "none"
    is_header_num = show_num and position.startswith("header")
    is_footer_num = show_num and position.startswith("footer")
    uses_header = is_header_num or bool(chapter_title)
    uses_footer = is_footer_num

    # Unlink ONLY the header/footer that this layout actually uses!
    _unlink_section_hf(section, header=uses_header, footer=uses_footer)
    if uses_header:
        _clear_hf(section.header)
    if uses_footer:
        _clear_hf(section.footer)
    if hide:
        return

    num_text = format_page_number(printed_num, "myanmar") if show_num else ""
    is_outer = position.endswith("outer")

    if is_header_num:
        if chapter_title and is_outer:
            p = section.header.paragraphs[0]
            p.text = ""
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            _add_header_tab_stops(p)
            line_text = (
                f"\t{chapter_title}\t{num_text}"
                if (printed_num or 1) % 2 == 1
                else f"{num_text}\t{chapter_title}"
            )
            run = p.add_run(line_text)
            run.font.name = font_name
            run.font.size = Pt(font_size_pt)
            _set_element_myanmar_font(run._r.get_or_add_rPr(), font_name, font_size_pt)
        elif chapter_title:
            _write_static_page_num(
                section.header,
                f"{chapter_title}  —  {num_text}",
                WD_ALIGN_PARAGRAPH.CENTER,
                font_name,
                font_size_pt,
            )
        else:
            align = (
                (
                    WD_ALIGN_PARAGRAPH.RIGHT
                    if (printed_num or 1) % 2 == 1
                    else WD_ALIGN_PARAGRAPH.LEFT
                )
                if is_outer
                else WD_ALIGN_PARAGRAPH.CENTER
            )
            _write_static_page_num(section.header, num_text, align, font_name, font_size_pt)
    else:
        if chapter_title:
            _write_static_page_num(
                section.header,
                chapter_title,
                WD_ALIGN_PARAGRAPH.CENTER,
                font_name,
                font_size_pt,
            )
        if show_num:
            align = (
                (
                    WD_ALIGN_PARAGRAPH.RIGHT
                    if (printed_num or 1) % 2 == 1
                    else WD_ALIGN_PARAGRAPH.LEFT
                )
                if is_outer
                else WD_ALIGN_PARAGRAPH.CENTER
            )
            _write_static_page_num(section.footer, num_text, align, font_name, font_size_pt)


def _configure_dynamic_arabic_section(
    doc: Document,
    section,
    start_num: int | None,
    *,
    hide_first_page: bool,
    position: str,
    font_name: str,
    font_size_pt: float,
    chapter_title: str = "",
) -> None:
    _apply_section_margins(section)
    if start_num is not None:
        _set_section_start_page(section, start_num)
    section.different_first_page_header_footer = hide_first_page

    show_num = start_num is not None and position != "none"
    is_header_num = show_num and position.startswith("header")
    is_footer_num = show_num and position.startswith("footer")
    is_outer = position.endswith("outer")
    uses_header = is_header_num or bool(chapter_title)
    uses_footer = is_footer_num

    _unlink_section_hf(
        section,
        header=uses_header,
        footer=uses_footer,
        first_page=hide_first_page,
        even_page=is_outer,
    )
    if uses_header:
        _clear_hf(section.header)
        if hide_first_page:
            _clear_hf(section.first_page_header)
        if is_outer:
            _clear_hf(section.even_page_header)
    if uses_footer:
        _clear_hf(section.footer)
        if hide_first_page:
            _clear_hf(section.first_page_footer)
        if is_outer:
            _clear_hf(section.even_page_footer)

    if is_header_num:
        if is_outer:
            doc.settings.odd_and_even_pages_header_footer = True
            _write_dynamic_page_field(
                section.header,
                WD_ALIGN_PARAGRAPH.RIGHT,
                font_name,
                font_size_pt,
                chapter_title=chapter_title,
                outer_side="right" if chapter_title else "",
            )
            _write_dynamic_page_field(
                section.even_page_header,
                WD_ALIGN_PARAGRAPH.LEFT,
                font_name,
                font_size_pt,
                chapter_title=chapter_title,
                outer_side="left" if chapter_title else "",
            )
        else:
            _write_dynamic_page_field(
                section.header,
                WD_ALIGN_PARAGRAPH.CENTER,
                font_name,
                font_size_pt,
                chapter_title=chapter_title,
            )
    else:
        if chapter_title:
            _write_static_page_num(
                section.header,
                chapter_title,
                WD_ALIGN_PARAGRAPH.CENTER,
                font_name,
                font_size_pt,
            )
        if show_num:
            if is_outer:
                doc.settings.odd_and_even_pages_header_footer = True
                _write_dynamic_page_field(
                    section.footer, WD_ALIGN_PARAGRAPH.RIGHT, font_name, font_size_pt
                )
                _write_dynamic_page_field(
                    section.even_page_footer,
                    WD_ALIGN_PARAGRAPH.LEFT,
                    font_name,
                    font_size_pt,
                )
            else:
                _write_dynamic_page_field(
                    section.footer, WD_ALIGN_PARAGRAPH.CENTER, font_name, font_size_pt
                )


def _accelerate_package_partnames(doc: Document) -> None:
    """Replace python-docx's O(N^2) next_partname scan with an O(1) counter on this Document."""
    package = doc.part.package
    existing = {part.partname for part in package.iter_parts()}
    counters: dict[str, int] = {}

    def fast_next_partname(template: str) -> PackURI:
        n = counters.get(template, 1)
        while True:
            candidate = template % n
            if candidate not in existing:
                counters[template] = n + 1
                existing.add(candidate)
                return PackURI(candidate)
            n += 1

    package.next_partname = fast_next_partname  # type: ignore[method-assign]


def export_project_to_docx(
    project: ProofreadProject,
    output_path: Path,
    *,
    default_font: str = "Pyidaungsu",
    default_size_pt: float = 12.0,
    page_breaks: bool = True,
    numbering: PageNumberingConfig | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> Path:
    """Export all non-excluded pages of a ProofreadProject to a formatted Word (.docx) file."""
    doc = Document()
    _accelerate_package_partnames(doc)
    _configure_document_styles(doc, default_font, default_size_pt)

    num_cfg = numbering if numbering is not None else project.numbering
    use_numbering = num_cfg.enabled and num_cfg.position != "none"
    total = max(project.page_count, max(project.pages.keys(), default=0))
    printed_map = project.printed_numbers_by_slot(num_cfg)
    chapter_map = project.active_chapter_by_slot()

    # Collect only active (non-excluded) pages:
    # (html_text, hide_header_and_num, printed_num, active_chapter_title, is_chapter_start)
    active_entries: list[tuple[str, bool, int | None, str, bool]] = []
    for slot in range(1, total + 1):
        state = project.pages.get(slot)
        if state is not None and state.excluded:
            continue
        html_text = state.html if state is not None else ""
        hide = state.hide_page_number if state is not None else False
        printed_num = printed_map.get(slot) if use_numbering else None
        ch_title = chapter_map.get(slot, "")
        is_ch_start = bool(state is not None and state.chapter_title.strip())
        active_entries.append((html_text, hide, printed_num, ch_title, is_ch_start))

    has_any_chapter = any(entry[3] for entry in active_entries)
    total_active = len(active_entries)

    def _report(done_idx: int) -> None:
        if progress_callback is not None and (
            done_idx % 10 == 0 or done_idx == total_active
        ):
            progress_callback(done_idx, total_active)

    if not active_entries:
        doc.add_paragraph("")
    elif not use_numbering and not has_any_chapter:
        for idx, (html_text, _hide, _printed, _ch, _is_ch) in enumerate(active_entries):
            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )
            if page_breaks and idx < total_active - 1:
                doc.add_page_break()
            _report(idx + 1)
    elif use_numbering and num_cfg.style == "myanmar":
        # Myanmar numerals: guaranteed exact ၁, ၂, ၃... + chapter header via clean sections
        for idx, (html_text, hide, printed_num, ch_title, _is_ch) in enumerate(active_entries):
            needs_hf = printed_num is not None or bool(ch_title)
            if needs_hf:
                sec = doc.sections[0] if idx == 0 else doc.add_section(WD_SECTION.NEW_PAGE)
                _configure_static_myanmar_section(
                    sec,
                    printed_num,
                    hide=hide,
                    position=num_cfg.position,
                    font_name=default_font,
                    font_size_pt=default_size_pt,
                    chapter_title=ch_title,
                )

            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )

            if not needs_hf and page_breaks and idx < total_active - 1:
                next_entry = active_entries[idx + 1]
                next_needs_hf = next_entry[2] is not None or bool(next_entry[3])
                if not next_needs_hf:
                    doc.add_page_break()
            _report(idx + 1)
    else:
        # Arabic dynamic {PAGE} field (or chapter-only headers without page numbers)
        first_numbered_idx = next(
            (i for i, entry in enumerate(active_entries) if entry[2] is not None),
            None,
        )

        def _starts_section(i: int) -> bool:
            _h, hide_i, printed_i, ch_i, is_ch_i = active_entries[i]
            if is_ch_i:
                return True
            if printed_i is not None and (i == first_numbered_idx or hide_i):
                return True
            if ch_i and hide_i:
                return True
            return False

        for idx, (html_text, hide, printed_num, ch_title, _is_ch) in enumerate(active_entries):
            if _starts_section(idx):
                sec = doc.sections[0] if idx == 0 else doc.add_section(WD_SECTION.NEW_PAGE)
                _configure_dynamic_arabic_section(
                    doc,
                    sec,
                    printed_num,
                    hide_first_page=hide,
                    position=num_cfg.position if use_numbering else "none",
                    font_name=default_font,
                    font_size_pt=default_size_pt,
                    chapter_title=ch_title,
                )

            _add_page_html_to_doc(
                doc,
                html_text,
                default_font=default_font,
                default_size_pt=default_size_pt,
            )

            if page_breaks and idx < total_active - 1:
                if not _starts_section(idx + 1):
                    doc.add_page_break()
            _report(idx + 1)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path
