"""Word-level reference/OCR diffing, per-difference review, and the report.

``difflib.SequenceMatcher`` (stdlib) runs over word tokens. Each difference keeps
its original OCR character span, so accepting a change can be applied without
disturbing the rest of the page. Accepted changes are replayed from the end of
the page, current text stays editable, and every page tracks how many
differences still have no Accept/Keep decision.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path

from lexo.proofread.reference import ReferenceDoc

_WORD_RE = re.compile(r"\S+")
PENDING = "pending"
ACCEPTED = "accepted"
KEPT = "kept"


@dataclass(frozen=True, slots=True)
class _Token:
    text: str
    start: int
    end: int


def _tokenize(text: str) -> list[_Token]:
    return [_Token(match.group(), match.start(), match.end()) for match in _WORD_RE.finditer(text)]


def _insertion_text(original: str, position: int, replacement: str) -> str:
    """Add the spaces an inserted word needs at its boundary."""
    if not replacement:
        return ""
    prefix = (
        " "
        if position > 0
        and not original[position - 1].isspace()
        and not replacement[0].isspace()
        else ""
    )
    suffix = (
        " "
        if position < len(original)
        and not original[position].isspace()
        and not replacement[-1].isspace()
        else ""
    )
    return prefix + replacement + suffix


@dataclass(frozen=True, slots=True)
class Difference:
    """One word-level difference between an OCR page and its reference page."""

    page: int  # 1-based
    kind: str  # replace | delete | insert
    ocr_start: int
    ocr_end: int
    ocr_text: str
    reference_text: str
    replacement: str

    @property
    def before(self) -> str:
        return self.ocr_text

    @property
    def after(self) -> str:
        return self.replacement.strip()


def compute_differences(page: int, ocr_text: str, reference_text: str) -> list[Difference]:
    """Return the differing word spans between OCR and reference."""
    ocr_tokens = _tokenize(ocr_text)
    ref_tokens = _tokenize(reference_text)
    matcher = difflib.SequenceMatcher(
        a=[token.text for token in ocr_tokens],
        b=[token.text for token in ref_tokens],
        autojunk=False,
    )
    differences: list[Difference] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i1 < i2:
            start, end = ocr_tokens[i1].start, ocr_tokens[i2 - 1].end
            ocr_text_span = ocr_text[start:end]
        else:
            start = ocr_tokens[i1].start if i1 < len(ocr_tokens) else len(ocr_text)
            end = start
            ocr_text_span = ""
        if j1 < j2:
            reference_span = reference_text[ref_tokens[j1].start : ref_tokens[j2 - 1].end]
        else:
            reference_span = ""
        kind = "replace" if i1 < i2 and j1 < j2 else ("delete" if i1 < i2 else "insert")
        replacement = (
            _insertion_text(ocr_text, start, reference_span)
            if kind == "insert"
            else reference_span
        )
        differences.append(
            Difference(
                page=page,
                kind=kind,
                ocr_start=start,
                ocr_end=end,
                ocr_text=ocr_text_span,
                reference_text=reference_span,
                replacement=replacement,
            )
        )
    return differences


def _deletion_span(original: str, start: int, end: int) -> tuple[int, int]:
    """Avoid leaving a double space where a deleted word was."""
    if start > 0 and end < len(original):
        left = original[start - 1]
        right = original[end]
        if left in " \t" and right in " \t":
            return start, end + 1
        if left in " \t" and right == "\n":
            return start - 1, end
    return start, end


@dataclass(frozen=True, slots=True)
class Decision:
    page: int
    action: str  # accepted | kept
    before: str
    after: str


class PageReview:
    """Review state for one page. Diffs are computed once against the OCR text."""

    def __init__(self, page_number: int, reference_text: str, ocr_text: str) -> None:
        self.page_number = page_number
        self.reference_text = reference_text
        self.original_text = ocr_text
        self._differences = compute_differences(page_number, ocr_text, reference_text)
        self._statuses = [PENDING] * len(self._differences)
        self._accepted: dict[int, tuple[int, int, str]] = {}
        self._decisions: list[Decision] = []

    @property
    def differences(self) -> tuple[Difference, ...]:
        return tuple(self._differences)

    def status(self, index: int) -> str:
        return self._statuses[index]

    def active_indices(self) -> list[int]:
        """Differences still shown in navigation (pending or explicitly kept)."""
        return [i for i, status in enumerate(self._statuses) if status != ACCEPTED]

    def pending_indices(self) -> list[int]:
        return [i for i, status in enumerate(self._statuses) if status == PENDING]

    def accept(self, index: int) -> None:
        if self._statuses[index] == ACCEPTED:
            return
        difference = self._differences[index]
        self._statuses[index] = ACCEPTED
        start, end = difference.ocr_start, difference.ocr_end
        if not difference.replacement:
            start, end = _deletion_span(self.original_text, start, end)
        self._accepted[index] = (start, end, difference.replacement)
        self._decisions.append(
            Decision(
                page=self.page_number,
                action=ACCEPTED,
                before=difference.before,
                after=difference.after,
            )
        )

    def keep(self, index: int) -> None:
        if self._statuses[index] != PENDING:
            return
        difference = self._differences[index]
        self._statuses[index] = KEPT
        self._decisions.append(
            Decision(
                page=self.page_number,
                action=KEPT,
                before=difference.before,
                after=difference.before,
            )
        )

    @property
    def current_text(self) -> str:
        """OCR text with accepted changes replayed, newest span first."""
        text = self.original_text
        for start, end, replacement in sorted(
            self._accepted.values(), key=lambda edit: (edit[0], edit[1]), reverse=True
        ):
            text = text[:start] + replacement + text[end:]
        return text

    def current_span(self, index: int) -> tuple[int, int]:
        """Map a difference's original OCR span into the current, edited text."""
        difference = self._differences[index]
        start, end = difference.ocr_start, difference.ocr_end
        shift = 0
        for edit_start, edit_end, replacement in self._accepted.values():
            if edit_end <= start:
                shift += len(replacement) - (edit_end - edit_start)
        return start + shift, end + shift

    @property
    def accepted_decisions(self) -> list[Decision]:
        return [decision for decision in self._decisions if decision.action == ACCEPTED]

    @property
    def kept_decisions(self) -> list[Decision]:
        return [decision for decision in self._decisions if decision.action == KEPT]

    @property
    def unreviewed(self) -> int:
        return len(self.pending_indices())


class ProofreadSession:
    """A reference document matched page-for-page to OCR page texts."""

    def __init__(self, reference: ReferenceDoc, page_texts: dict[int, str]) -> None:
        self.reference = reference
        by_number = reference.by_number()
        self.reviews: dict[int, PageReview] = {}
        self.missing_reference_pages: list[int] = []
        for page_index in sorted(page_texts):
            number = page_index + 1
            reference_page = by_number.get(number)
            if reference_page is None:
                self.missing_reference_pages.append(number)
                continue
            self.reviews[page_index] = PageReview(
                page_number=number,
                reference_text=reference_page.text,
                ocr_text=page_texts[page_index],
            )

    def review_for(self, page_index: int) -> PageReview | None:
        return self.reviews.get(page_index)

    def current_text(self, page_index: int, fallback: str) -> str:
        review = self.reviews.get(page_index)
        return review.current_text if review is not None else fallback

    @property
    def total_unreviewed(self) -> int:
        return sum(review.unreviewed for review in self.reviews.values())

    @property
    def total_accepted(self) -> int:
        return sum(len(review.accepted_decisions) for review in self.reviews.values())

    @property
    def total_kept(self) -> int:
        return sum(len(review.kept_decisions) for review in self.reviews.values())


def render_corrections_report(
    session: ProofreadSession,
    *,
    source_name: str,
    reference_name: str,
) -> str:
    """Render ``corrections_report.md``: per page, accepted before -> after."""
    lines = [
        "# Corrections Report",
        "",
        f"- Source: {source_name}",
        f"- Reference: {reference_name}",
        f"- Pages reviewed: {len(session.reviews)}",
        f"- Accepted changes: {session.total_accepted}",
        f"- Kept OCR differences: {session.total_kept}",
        f"- Unreviewed differences: {session.total_unreviewed}",
        "",
    ]
    for page_index in sorted(session.reviews):
        review = session.reviews[page_index]
        lines.extend(
            [
                f"## Page {review.page_number}",
                "",
                f"- Accepted changes: {len(review.accepted_decisions)}",
                f"- Kept OCR differences: {len(review.kept_decisions)}",
                f"- Unreviewed differences: {review.unreviewed}",
            ]
        )
        for decision in review.accepted_decisions:
            lines.append(f"- Before: {decision.before!r} -> After: {decision.after!r}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_corrections_report(
    path: Path,
    session: ProofreadSession,
    *,
    source_name: str,
    reference_name: str,
) -> None:
    path.write_text(
        render_corrections_report(
            session, source_name=source_name, reference_name=reference_name
        ),
        encoding="utf-8",
    )
