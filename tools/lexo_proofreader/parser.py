"""Parse Lexo-exported .txt and .md OCR files into per-page HTML/text."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

# Matches Lexo .txt (`--- Page 1 ---`), Lexo .md (`## Page 1`),
# and common variants (`=== Page 1 ===`, `# Page 1`, `### Page 1`).
_PAGE_MARKER_RE = re.compile(
    r"^\s*(?:---+\s*Page\s+(\d+)\s*---+|\={3,}\s*Page\s+(\d+)\s*\={3,}|#{1,3}\s+Page\s+(\d+)\s*)$",
    re.IGNORECASE,
)

# YAML frontmatter at the top of Lexo .md exports
_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n.*?\r?\n---\s*(?:\r?\n|$)", re.DOTALL)


@dataclass(frozen=True)
class ParsedOcr:
    """Result of parsing an OCR text or markdown file."""

    pages: dict[int, str]  # 1-based page number -> raw text
    is_markdown: bool
    has_markers: bool


def strip_frontmatter(text: str) -> str:
    """Remove leading YAML frontmatter block if present."""
    return _FRONTMATTER_RE.sub("", text, count=1)


def parse_ocr_text(content: str, *, is_markdown: bool = False) -> ParsedOcr:
    """Split Lexo OCR output into 1-based page number -> page text."""
    # Normalize BOM and line endings
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if is_markdown:
        cleaned = strip_frontmatter(cleaned)

    pages: dict[int, list[str]] = {}
    current_page: int | None = None
    has_markers = False

    for line in cleaned.split("\n"):
        match = _PAGE_MARKER_RE.match(line)
        if match:
            has_markers = True
            page_str = match.group(1) or match.group(2) or match.group(3)
            current_page = int(page_str)
            pages.setdefault(current_page, [])
            continue
        if current_page is not None:
            pages[current_page].append(line)

    if not has_markers:
        body = cleaned.strip()
        return ParsedOcr(
            pages={1: body} if body else {},
            is_markdown=is_markdown,
            has_markers=False,
        )

    result = {
        page_num: "\n".join(lines).strip()
        for page_num, lines in sorted(pages.items())
    }
    return ParsedOcr(pages=result, is_markdown=is_markdown, has_markers=True)


def parse_ocr_file(path: Path) -> ParsedOcr:
    """Read and parse a .txt or .md OCR file."""
    is_md = path.suffix.lower() in {".md", ".markdown"}
    content = path.read_text(encoding="utf-8")
    return parse_ocr_text(content, is_markdown=is_md)


def _inline_md_to_html(escaped: str) -> str:
    """Convert basic inline markdown (**bold**, *italic*) on already-escaped text."""
    # Bold: **text**
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    # Italic: *text* (avoid matching inside already-converted tags)
    escaped = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", escaped)
    return escaped


def page_text_to_html(
    text: str,
    *,
    is_markdown: bool = False,
    font_family: str = "Pyidaungsu",
    font_size_pt: float = 12.0,
) -> str:
    """Convert a page's plain text or markdown into clean HTML for QTextEdit."""
    base_style = f"font-family:'{font_family}'; font-size:{font_size_pt:g}pt;"
    if not text.strip():
        return f"<p style=\"{base_style}\"><br/></p>"

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue

        if is_markdown:
            heading_match = re.match(r"^(#{1,3})\s+(.+)$", stripped)
            if heading_match:
                level = len(heading_match.group(1))
                heading_text = _inline_md_to_html(html.escape(heading_match.group(2).strip()))
                h_sizes = {1: font_size_pt + 6, 2: font_size_pt + 4, 3: font_size_pt + 2}
                h_size = h_sizes[level]
                h_style = (
                    f"font-family:'{font_family}'; font-size:{h_size:g}pt; font-weight:bold;"
                )
                blocks.append(f'<h{level} style="{h_style}">{heading_text}</h{level}>')
                continue

        escaped = html.escape(raw_line)
        if is_markdown:
            escaped = _inline_md_to_html(escaped)
        blocks.append(f'<p style="{base_style}">{escaped}</p>')

    return "\n".join(blocks) if blocks else f'<p style="{base_style}"><br/></p>'


@dataclass(frozen=True)
class ParsedDocx:
    """Result of parsing a Word (.docx) file into 1-based page number -> rich HTML."""

    pages_html: dict[int, str]
    has_page_breaks: bool


_DOCX_ALIGN_TO_CSS = {
    WD_ALIGN_PARAGRAPH.LEFT: "left",
    WD_ALIGN_PARAGRAPH.CENTER: "center",
    WD_ALIGN_PARAGRAPH.RIGHT: "right",
    WD_ALIGN_PARAGRAPH.JUSTIFY: "justify",
}


def _docx_paragraph_has_page_break_before(p_el) -> bool:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        return False
    pbb = ppr.find(qn("w:pageBreakBefore"))
    if pbb is None:
        return False
    val = (pbb.get(qn("w:val")) or "true").lower()
    return val not in {"0", "false", "off"}


def _docx_paragraph_ends_section_page(p_el) -> bool:
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        return False
    sect_pr = ppr.find(qn("w:sectPr"))
    if sect_pr is None:
        return False
    sec_type = sect_pr.find(qn("w:type"))
    if sec_type is not None and (sec_type.get(qn("w:val")) or "").lower() == "continuous":
        return False
    return True


def _docx_paragraph_tag(paragraph) -> tuple[str, int]:
    style_name = (paragraph.style.name or "").strip().lower() if paragraph.style else ""
    if style_name.startswith("heading 1"):
        return "h1", 1
    if style_name.startswith("heading 2"):
        return "h2", 2
    if style_name.startswith("heading 3"):
        return "h3", 3
    return "p", 0


def _docx_paragraph_style_css(
    paragraph,
    *,
    heading_level: int,
    default_font: str,
    default_size_pt: float,
) -> tuple[str, str]:
    """Return (align_attr, inline_css_style) for a Word paragraph."""
    h_sizes = {1: default_size_pt + 6, 2: default_size_pt + 4, 3: default_size_pt + 2}
    base_size = h_sizes.get(heading_level, default_size_pt)
    css_parts = [f"font-family:'{default_font}'", f"font-size:{base_size:g}pt"]
    if heading_level > 0:
        css_parts.append("font-weight:bold")

    align_css = _DOCX_ALIGN_TO_CSS.get(paragraph.alignment)
    align_attr = f' align="{align_css}"' if align_css else ""
    if align_css:
        css_parts.append(f"text-align:{align_css}")

    pf = paragraph.paragraph_format
    if pf.first_line_indent is not None and pf.first_line_indent.pt > 0:
        css_parts.append(f"text-indent:{pf.first_line_indent.pt:g}px")
    if pf.left_indent is not None and pf.left_indent.pt > 0:
        css_parts.append(f"margin-left:{pf.left_indent.pt:g}px")
    if pf.right_indent is not None and pf.right_indent.pt > 0:
        css_parts.append(f"margin-right:{pf.right_indent.pt:g}px")
    if pf.space_before is not None and pf.space_before.pt > 0:
        css_parts.append(f"margin-top:{pf.space_before.pt:g}px")
    if pf.space_after is not None and pf.space_after.pt > 0:
        css_parts.append(f"margin-bottom:{pf.space_after.pt:g}px")
    if isinstance(pf.line_spacing, int | float) and 0.8 <= pf.line_spacing <= 3.0:
        css_parts.append(f"line-height:{pf.line_spacing * 100:g}%")

    return align_attr, "; ".join(css_parts) + ";"


def _docx_run_to_html_segments(run) -> list[tuple[str, bool]]:
    """Convert a Word run into list of (html_fragment, is_page_break)."""
    styles: list[str] = []
    if run.font.name:
        styles.append(f"font-family:'{run.font.name}'")
    if run.font.size is not None:
        styles.append(f"font-size:{run.font.size.pt:g}pt")
    style_attr = f' style="{"; ".join(styles)};"' if styles else ""

    def wrap_text(raw: str) -> str:
        out = html.escape(raw)
        if run.underline:
            out = f"<u>{out}</u>"
        if run.italic:
            out = f"<i>{out}</i>"
        if run.bold:
            out = f"<b>{out}</b>"
        if style_attr:
            out = f"<span{style_attr}>{out}</span>"
        return out

    segments: list[tuple[str, bool]] = []
    buf: list[str] = []

    for child in run._r:
        tag = child.tag
        if tag == qn("w:t") and child.text:
            buf.append(child.text)
        elif tag == qn("w:tab"):
            buf.append("\t")
        elif tag == qn("w:br"):
            br_type = (child.get(qn("w:type")) or "").lower()
            if br_type == "page":
                if buf:
                    segments.append((wrap_text("".join(buf)), False))
                    buf.clear()
                segments.append(("", True))
            else:
                if buf:
                    segments.append((wrap_text("".join(buf)), False))
                    buf.clear()
                segments.append(("<br/>", False))

    if buf:
        segments.append((wrap_text("".join(buf)), False))
    return segments


def _docx_table_to_html(
    table: Table,
    *,
    font_family: str,
    font_size_pt: float,
) -> str:
    """Convert a Word table into an editable HTML <table> preserving cell formatting."""
    rows_html: list[str] = []
    for row in table.rows:
        cells_html: list[str] = []
        seen_tcs: set[int] = set()
        for cell in row.cells:
            # Skip duplicate references for horizontally merged cells
            tc_id = id(cell._tc)
            if tc_id in seen_tcs:
                continue
            seen_tcs.add(tc_id)

            cell_blocks: list[str] = []
            for p in cell.paragraphs:
                tag, h_level = _docx_paragraph_tag(p)
                align_attr, css = _docx_paragraph_style_css(
                    p,
                    heading_level=h_level,
                    default_font=font_family,
                    default_size_pt=font_size_pt,
                )
                frags: list[str] = []
                for run in p.runs:
                    for frag, _is_pb in _docx_run_to_html_segments(run):
                        if frag:
                            frags.append(frag)
                inner = "".join(frags) if frags else "<br/>"
                cell_blocks.append(f'<{tag}{align_attr} style="{css}">{inner}</{tag}>')

            cell_content = "".join(cell_blocks) if cell_blocks else "<br/>"
            cells_html.append(
                f'<td style="border:1px solid #cbd5e1; padding:4px 8px;">{cell_content}</td>'
            )
        if cells_html:
            rows_html.append("<tr>" + "".join(cells_html) + "</tr>")

    if not rows_html:
        return ""
    return (
        '<table width="100%" cellspacing="0" cellpadding="4"'
        ' style="border-collapse:collapse; margin-top:6px; margin-bottom:6px;">'
        + "".join(rows_html)
        + "</table>"
    )


def parse_docx_file(
    path: Path,
    *,
    font_family: str = "Pyidaungsu",
    font_size_pt: float = 12.0,
) -> ParsedDocx:
    """Parse a Word (.docx) file into 1-based page -> rich HTML (paragraphs + tables).

    Splits pages on explicit Word page breaks (<w:br w:type="page"/>),
    pageBreakBefore, and non-continuous section breaks (<w:sectPr>).
    Falls back to `--- Page N ---` / `## Page N` text markers if no breaks exist.
    """
    doc = Document(str(path))
    base_style = f"font-family:'{font_family}'; font-size:{font_size_pt:g}pt;"
    base_empty = f'<p style="{base_style}"><br/></p>'

    pages_blocks: list[list[str]] = [[]]
    has_breaks = False
    p_tag = qn("w:p")
    tbl_tag = qn("w:tbl")

    for child in doc.element.body:
        if child.tag == tbl_tag:
            tbl_html = _docx_table_to_html(
                Table(child, doc),
                font_family=font_family,
                font_size_pt=font_size_pt,
            )
            if tbl_html:
                pages_blocks[-1].append(tbl_html)
            continue

        if child.tag != p_tag:
            continue

        paragraph = Paragraph(child, doc)
        p_el = paragraph._p
        if _docx_paragraph_has_page_break_before(p_el) and pages_blocks[-1]:
            has_breaks = True
            pages_blocks.append([])

        tag, h_level = _docx_paragraph_tag(paragraph)
        align_attr, css = _docx_paragraph_style_css(
            paragraph,
            heading_level=h_level,
            default_font=font_family,
            default_size_pt=font_size_pt,
        )

        # Split paragraph runs across any embedded explicit page breaks
        chunk_html: list[str] = []
        had_inline_break = False

        for run in paragraph.runs:
            for frag, is_pb in _docx_run_to_html_segments(run):
                if is_pb:
                    had_inline_break = True
                    has_breaks = True
                    if chunk_html:
                        pages_blocks[-1].append(
                            f'<{tag}{align_attr} style="{css}">{"".join(chunk_html)}</{tag}>'
                        )
                        chunk_html.clear()
                    pages_blocks.append([])
                elif frag:
                    chunk_html.append(frag)

        if chunk_html:
            pages_blocks[-1].append(
                f'<{tag}{align_attr} style="{css}">{"".join(chunk_html)}</{tag}>'
            )
        elif not had_inline_break:
            # Preserve intentional blank paragraph if not just an empty page-break carrier
            if not _docx_paragraph_ends_section_page(p_el):
                pages_blocks[-1].append(f'<{tag}{align_attr} style="{css}"><br/></{tag}>')

        if _docx_paragraph_ends_section_page(p_el):
            has_breaks = True
            pages_blocks.append([])

    # Drop trailing empty page if caused solely by a final trailing section break
    if len(pages_blocks) > 1 and not pages_blocks[-1]:
        pages_blocks.pop()

    # Fallback: if no Word page/section breaks were found, check for `--- Page N ---` / `## Page N`
    if not has_breaks:
        raw_text = "\n".join(p.text for p in doc.paragraphs)
        marker_parsed = parse_ocr_text(raw_text, is_markdown=False)
        if marker_parsed.has_markers:
            pages_html = {
                num: page_text_to_html(
                    txt,
                    is_markdown=False,
                    font_family=font_family,
                    font_size_pt=font_size_pt,
                )
                for num, txt in marker_parsed.pages.items()
            }
            return ParsedDocx(pages_html=pages_html, has_page_breaks=True)

    pages_html = {
        idx + 1: ("\n".join(blocks) if blocks else base_empty)
        for idx, blocks in enumerate(pages_blocks)
    }
    return ParsedDocx(pages_html=pages_html, has_page_breaks=has_breaks)
