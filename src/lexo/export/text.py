"""Plain text export: page-exact, one ``--- Page N ---`` marker per page.

Each page is written as a ``--- Page N ---`` header (1-based) followed by the
page text, with a blank line between pages. Failed pages include the marker plus
an error line; empty pages include the marker plus a no-text note. This keeps
page boundaries visible in the .txt output (the Markdown exporter already uses
``## Page N``).
"""

from __future__ import annotations

from lexo.domain.models import ExtractedDoc, TextKind


def to_text(doc: ExtractedDoc) -> str:
    blocks: list[str] = []
    for page in doc.pages:
        header = f"--- Page {page.index + 1} ---"
        if page.kind == TextKind.FAILED:
            message = page.error or "unknown error"
            body = f"(OCR failed on this page: {message})"
        else:
            body = page.text.strip()
            if not body:
                body = "(no text on this page)"
        blocks.append(f"{header}\n{body}")
    return "\n\n".join(blocks).strip() + "\n"
