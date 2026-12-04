"""Parse Lexo-exported .txt and .md OCR files into per-page HTML/text."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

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
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if not paragraph_lines:
            return
        joined = "<br/>".join(paragraph_lines)
        blocks.append(f"<p style=\"{base_style}\">{joined}</p>")
        paragraph_lines.clear()

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            flush_paragraph()
            continue

        if is_markdown:
            heading_match = re.match(r"^(#{1,3})\s+(.+)$", stripped)
            if heading_match:
                flush_paragraph()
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
        paragraph_lines.append(escaped)

    flush_paragraph()
    return "\n".join(blocks) if blocks else f"<p style=\"{base_style}\"><br/></p>"
