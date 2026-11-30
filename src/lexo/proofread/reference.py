"""Load a proofreading reference from a marked .md/.txt or a .docx file.

Marked Markdown/plain text is the primary format: pages are separated by
``## Page N`` headings. A .docx reference is accepted only when it contains
explicit page-break elements; Lexo never guesses page boundaries from blank
lines, headings, or word counts. If no explicit breaks exist, callers get a
:class:`ReferenceFormatError` telling the user to supply a marked .md instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_MARKED_PAGE_RE = re.compile(r"^##[ \t]+Page[ \t]+(\d+)[ \t]*$", re.MULTILINE | re.IGNORECASE)
_TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


class ReferenceFormatError(ValueError):
    """The reference file has no reliable page boundaries."""


@dataclass(frozen=True, slots=True)
class ReferencePage:
    number: int  # 1-based
    text: str


@dataclass(frozen=True, slots=True)
class ReferenceDoc:
    path: Path | None
    pages: tuple[ReferencePage, ...]
    source_format: str

    def by_number(self) -> dict[int, ReferencePage]:
        return {page.number: page for page in self.pages}


def parse_marked_text(text: str, *, path: Path | None = None) -> ReferenceDoc:
    """Split text on ``## Page N`` headings (the primary reference format)."""
    matches = list(_MARKED_PAGE_RE.finditer(text))
    if not matches:
        raise ReferenceFormatError(
            "No '## Page N' markers were found. Save the reference as a marked "
            "Markdown file with a '## Page N' heading for each page "
            "(or use a .docx with explicit page breaks)."
        )
    pages: list[ReferencePage] = []
    seen: set[int] = set()
    for position, match in enumerate(matches):
        number = int(match.group(1))
        if number in seen:
            raise ReferenceFormatError(f"Duplicate page marker: ## Page {number}")
        seen.add(number)
        start = match.end()
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        body = text[start:end]
        body = body.lstrip("\r\n").rstrip()
        pages.append(ReferencePage(number=number, text=body))
    return ReferenceDoc(path=path, pages=tuple(pages), source_format="marked-text")


def _run_fragments(paragraph: object) -> list[str]:
    """Text fragments between explicit page breaks inside one paragraph."""
    from docx.oxml.ns import qn

    fragments: list[str] = [""]
    for run in paragraph.runs:  # type: ignore[attr-defined]
        for child in run._r.iter():
            if child.tag == qn("w:t"):
                fragments[-1] += child.text or ""
            elif child.tag == qn("w:tab"):
                fragments[-1] += "\t"
            elif child.tag == qn("w:cr"):
                fragments[-1] += "\n"
            elif child.tag == qn("w:br") and child.get(qn("w:type")) == "page":
                fragments.append("")
    return fragments


def _collect_docx_text(path: Path) -> list[str]:
    from docx import Document

    document = Document(str(path))
    pages: list[str] = [""]
    saw_explicit_break = False

    def add_paragraph(paragraph: object) -> None:
        nonlocal saw_explicit_break
        fmt = getattr(paragraph, "paragraph_format", None)
        if fmt is not None and getattr(fmt, "page_break_before", False):
            # An explicit "page break before" is a page boundary too.
            if pages[-1].strip():
                pages.append("")
            saw_explicit_break = True
        fragments = _run_fragments(paragraph)
        for position, fragment in enumerate(fragments):
            if position:
                pages.append("")
                saw_explicit_break = True
            pages[-1] += fragment
        pages[-1] += "\n"

    for paragraph in document.paragraphs:
        add_paragraph(paragraph)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    add_paragraph(paragraph)

    if not saw_explicit_break:
        raise ReferenceFormatError(
            f"{path.name} has no explicit page breaks. Export it as a marked .md "
            "with a '## Page N' heading for each page; Lexo will not guess page "
            "boundaries."
        )
    cleaned = [page.rstrip() for page in pages]
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    if not cleaned:
        raise ReferenceFormatError(f"{path.name} has no text after its page breaks.")
    return cleaned


def parse_docx_reference(path: Path) -> ReferenceDoc:
    """Split a .docx only on explicit page-break elements."""
    try:
        texts = _collect_docx_text(path)
    except ModuleNotFoundError as exc:  # pragma: no cover - dependency issue
        raise ReferenceFormatError(
            "Reading .docx references needs the python-docx package. "
            "Install it, or use a marked .md reference instead."
        ) from exc
    pages = tuple(ReferencePage(number=i + 1, text=text) for i, text in enumerate(texts))
    return ReferenceDoc(path=path, pages=pages, source_format="docx")


def load_reference(path: Path) -> ReferenceDoc:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return parse_docx_reference(path)
    if suffix in _TEXT_SUFFIXES:
        return parse_marked_text(path.read_text(encoding="utf-8-sig"), path=path)
    raise ReferenceFormatError(
        f"Unsupported reference format: {path.suffix or '(no extension)'}. "
        "Use a marked .md/.txt file or a .docx with explicit page breaks."
    )
