"""HTML export: passes through Google Docs OCR HTML, keeping headings/bold/tables.

When the Google Drive provider exports a page as ``text/html`` instead of
``text/plain``, the page text contains HTML markup that preserves headings,
bold, and tables that Google Docs OCR detected. This exporter wraps the per-page
HTML in a minimal document with ``<!-- Page N -->`` comment separators.

The Drive HTML wrapper (``<html>``, ``<head>``, ``<title>``, ``<body>``) is
stripped so only the inner body content is kept - the same idea as
``_strip_export_title`` for the plain-text path. Plain-text pages (for example a
digital PDF's text layer) are escaped and wrapped in a paragraph instead of
being injected as raw markup.
"""

from __future__ import annotations

import html
import re

from lexo.domain.models import ExtractedDoc, TextKind

_BODY_RE = re.compile(r"<body[^>]*>(.*)</body>", re.DOTALL | re.IGNORECASE)
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")


def _strip_drive_wrapper(page_html: str) -> str:
    """Extract the inner body from a Drive HTML export, or return as-is."""
    match = _BODY_RE.search(page_html)
    if match:
        return match.group(1).strip()
    return page_html.strip()


def _as_html(body: str) -> str:
    """Keep real markup; escape plain text so angle brackets stay literal."""
    if _TAG_RE.search(body):
        return body
    return "<p>" + html.escape(body).replace("\n", "<br>\n") + "</p>"


def to_html(doc: ExtractedDoc) -> str:
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="my">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{html.escape(doc.source_name)}</title>",
        "</head>",
        "<body>",
    ]
    for page in doc.pages:
        parts.append(f"<!-- Page {page.index + 1} -->")
        if page.kind == TextKind.FAILED:
            message = html.escape(page.error or "unknown error")
            parts.append(f"<p>(OCR failed on this page: {message})</p>")
        else:
            body = _strip_drive_wrapper(page.text)
            parts.append(_as_html(body) if body else "<p>(no text on this page)</p>")
    parts.extend(["</body>", "</html>"])
    return "\n".join(parts) + "\n"
