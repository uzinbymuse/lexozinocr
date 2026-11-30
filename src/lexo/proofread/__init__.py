"""Reference-diff proofreading: load reference pages and compare them to OCR.

The public helpers here are pure Python (no Qt), so the diff engine and report
format are testable without a display. The GUI layers a review bar and text
highlights on top of :class:`ProofreadSession`.
"""

from __future__ import annotations

from lexo.proofread.reference import (
    ReferenceDoc,
    ReferenceFormatError,
    ReferencePage,
    load_reference,
    parse_docx_reference,
    parse_marked_text,
)
from lexo.proofread.review import (
    Decision,
    Difference,
    PageReview,
    ProofreadSession,
    compute_differences,
    render_corrections_report,
    write_corrections_report,
)

__all__ = [
    "Decision",
    "Difference",
    "PageReview",
    "ProofreadSession",
    "ReferenceDoc",
    "ReferenceFormatError",
    "ReferencePage",
    "compute_differences",
    "load_reference",
    "parse_docx_reference",
    "parse_marked_text",
    "render_corrections_report",
    "write_corrections_report",
]
