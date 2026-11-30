"""Reference-diff proofreading UI: load a reference, navigate and accept diffs.

The heavy lifting is in :mod:`lexo.proofread` (pure Python). This mixin only
maps that model onto the existing page image + editable text layout: highlights
live in the same text pane, the page strip still drives page navigation, and
accepted changes go through the normal per-page edit store so the existing
export path stays authoritative.
"""

from __future__ import annotations

from pathlib import Path

from lexo.gui.qt import (
    QColor,
    QFileDialog,
    QMessageBox,
    QTextCharFormat,
    QTextCursor,
    QTextEdit,
)
from lexo.proofread import (
    PageReview,
    ProofreadSession,
    ReferenceFormatError,
    load_reference,
    write_corrections_report,
)

_PENDING_COLOR = "#fff3bf"
_KEPT_COLOR = "#a8d5ff"
_CURRENT_COLOR = "#ffd166"
_HIGHLIGHT_TEXT = "#141a21"


class ProofreadMixin:
    # loading

    def load_reference(self) -> None:
        if self.document is None or self.page_count == 0:
            QMessageBox.information(
                self, "Load reference", "Open a document and run OCR first."
            )
            return
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Load reference",
            "",
            "References (*.md *.markdown *.txt *.docx);;Marked text (*.md *.txt);;"
            "Word document (*.docx)",
        )
        if not filename:
            return
        path = Path(filename)
        try:
            reference = load_reference(path)
        except (OSError, ReferenceFormatError) as exc:
            QMessageBox.warning(self, "Reference not usable", str(exc))
            return
        page_texts = {index: self.effective_text(index) for index in range(self.page_count)}
        if not any(text.strip() for text in page_texts.values()):
            QMessageBox.information(
                self,
                "Load reference",
                "This document has no text yet. Run OCR or extract its text layer first.",
            )
            return
        session = ProofreadSession(reference, page_texts)
        if not session.reviews:
            QMessageBox.warning(
                self,
                "Reference not usable",
                "The reference has no page numbers that match this document.",
            )
            return
        self.reference = reference
        self.review_session = session
        self.diff_page = None
        self.diff_index = None
        self._reset_diff_cursor()
        self._refresh()
        self.notify(
            f"Reference loaded: {len(session.reviews)} page(s) matched"
            f" · {session.total_unreviewed} difference(s)"
        )

    # navigation

    def _diff_entries(self) -> list[tuple[int, int]]:
        session = getattr(self, "review_session", None)
        if session is None:
            return []
        return [
            (page, index)
            for page in sorted(session.reviews)
            for index in session.reviews[page].active_indices()
        ]

    def _reset_diff_cursor(self) -> None:
        session = getattr(self, "review_session", None)
        if session is None:
            self.diff_page = self.diff_index = None
            return
        review = session.review_for(self.current)
        active = review.active_indices() if review is not None else []
        if active:
            self.diff_page, self.diff_index = self.current, active[0]
        else:
            self.diff_page = self.diff_index = None

    def rebuild_review_session(self) -> None:
        """Recompare the loaded reference after an OCR/extract run changes text."""
        reference = getattr(self, "reference", None)
        if reference is None or self.page_count == 0:
            return
        page_texts = {
            index: self.effective_text(index) for index in range(self.page_count)
        }
        self.review_session = ProofreadSession(reference, page_texts)
        self.diff_page = self.diff_index = None
        self._reset_diff_cursor()

    def _ensure_diff_cursor(self) -> PageReview | None:
        session = getattr(self, "review_session", None)
        if session is None:
            return None
        review = session.review_for(self.current)
        if review is None:
            return None
        active = review.active_indices()
        if not active:
            self.diff_page = self.diff_index = None
            return review
        if self.diff_page != self.current or self.diff_index not in active:
            self.diff_page, self.diff_index = self.current, active[0]
        return review

    def _goto_difference(self, page: int, index: int) -> None:
        self.diff_page, self.diff_index = page, index
        if self.current != page:
            self.pages.setCurrentRow(page)
        self._refresh_proofread_view(focus=True)

    def _move_difference(self, step: int) -> None:
        entries = self._diff_entries()
        if not entries:
            self.notify("No differences to review")
            return
        current = (self.diff_page, self.diff_index)
        if current in entries:
            position = entries.index(current)
            target = entries[(position + step) % len(entries)]
        elif step > 0:
            target = next(
                (entry for entry in entries if entry[0] >= self.current), entries[0]
            )
        else:
            target = next(
                (entry for entry in reversed(entries) if entry[0] <= self.current),
                entries[-1],
            )
        self._goto_difference(*target)

    def next_difference(self) -> None:
        self._move_difference(1)

    def previous_difference(self) -> None:
        self._move_difference(-1)

    # accept / keep

    def _current_review_and_diff(self) -> tuple[PageReview, int] | None:
        session = getattr(self, "review_session", None)
        if session is None:
            return None
        review = self._ensure_diff_cursor()
        if review is None or self.diff_index is None:
            return None
        if self.diff_index not in review.active_indices():
            return None
        return review, self.diff_index

    def _apply_review_text(self, page_index: int) -> None:
        session = getattr(self, "review_session", None)
        if session is None or page_index != self.current:
            return
        review = session.review_for(page_index)
        if review is None:
            return
        self.text.blockSignals(True)
        self.text.setPlainText(review.current_text)
        self.text.blockSignals(False)
        self._save_current_text()

    def _after_removal(self, page: int, index: int) -> None:
        review = self.review_session.review_for(page) if self.review_session else None
        if review is not None:
            remaining = review.active_indices()
            if remaining:
                target = next((item for item in remaining if item > index), None)
                self._goto_difference(page, target if target is not None else remaining[0])
                return
        entries = self._diff_entries()
        if not entries:
            self.diff_page = self.diff_index = None
            self._refresh()
            return
        target = next((entry for entry in entries if entry > (page, index)), entries[0])
        self._goto_difference(*target)

    def accept_difference(self) -> None:
        current = self._current_review_and_diff()
        if current is None:
            return
        review, index = current
        page = self.current
        review.accept(index)
        self._apply_review_text(page)
        self._refresh()
        self._after_removal(page, index)

    def keep_difference(self) -> None:
        current = self._current_review_and_diff()
        if current is None:
            return
        review, index = current
        review.keep(index)
        self._refresh()
        self._move_difference(1)

    # highlighting / status

    def _refresh_proofread_view(self, *, focus: bool = False) -> None:
        if not hasattr(self, "reference_label"):
            return
        session = getattr(self, "review_session", None)
        if session is None:
            self.reference_label.setText("No reference loaded")
            self.text.setExtraSelections([])
            self._set_proofread_actions(False, False)
            return

        review = self._ensure_diff_cursor()
        entries = self._diff_entries()
        name = self.reference.path.name if self.reference and self.reference.path else "reference"
        if review is None:
            self.reference_label.setText(f"{name} · no page {self.current + 1}")
            self.text.setExtraSelections([])
            self._set_proofread_actions(True, bool(entries))
            return
        active = review.active_indices()
        if not active:
            self.reference_label.setText(
                f"{name} · page {self.current + 1}: no differences"
                f" · {session.total_unreviewed} unreviewed elsewhere"
            )
            self.text.setExtraSelections([])
            self._set_proofread_actions(True, bool(entries))
            return
        position = active.index(self.diff_index) + 1 if self.diff_index in active else 1
        self.reference_label.setText(
            f"{name} · page {self.current + 1} diff {position}/{len(active)}"
            f" · {review.unreviewed} unreviewed"
        )
        self._set_proofread_actions(True, True)
        self._highlight_differences(review, focus=focus)

    def _set_proofread_actions(self, loaded: bool, has_diff: bool) -> None:
        busy = self.worker is not None or self.edit_worker is not None
        self.load_reference_act.setEnabled(self.page_count > 0 and not busy)
        self.export_corrected_act.setEnabled(loaded and self.doc is not None and not busy)
        self.prev_diff_act.setEnabled(loaded and has_diff and not busy)
        self.next_diff_act.setEnabled(loaded and has_diff and not busy)
        self.accept_diff_act.setEnabled(loaded and has_diff and not busy)
        self.keep_diff_act.setEnabled(loaded and has_diff and not busy)

    def _highlight_differences(self, review: PageReview, *, focus: bool) -> None:
        text = self.text.toPlainText()
        selections = []
        current_cursor = None
        for index in review.active_indices():
            start, end = review.current_span(index)
            start = min(start, len(text))
            end = min(end, len(text))
            if start == end:
                if end < len(text):
                    end += 1
                elif start > 0:
                    start -= 1
                else:
                    continue
            cursor = QTextCursor(self.text.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            fmt = QTextCharFormat()
            is_current = self.diff_page == self.current and index == self.diff_index
            if is_current:
                background = _CURRENT_COLOR
            elif review.status(index) == "kept":
                background = _KEPT_COLOR
            else:
                background = _PENDING_COLOR
            fmt.setBackground(QColor(background))
            fmt.setForeground(QColor(_HIGHLIGHT_TEXT))
            fmt.setToolTip(
                f"Reference: {review.differences[index].reference_text or '(deleted)'}"
            )
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = fmt
            selections.append(selection)
            if is_current:
                current_cursor = cursor
        self.text.setExtraSelections(selections)
        if focus and current_cursor is not None:
            self.text.setTextCursor(current_cursor)
            self.text.centerCursor()

    # corrected export

    def export_corrected(self) -> None:
        if getattr(self, "review_session", None) is None:
            QMessageBox.information(
                self, "Export corrected", "Load a reference and review differences first."
            )
            return
        self._save_current_text()
        doc = self.assembled_doc()
        if doc is None:
            QMessageBox.information(
                self, "Export corrected", "Run extraction or OCR before exporting."
            )
            return
        default_name = f"{Path(doc.source_name).stem}_corrected.md"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export corrected",
            default_name,
            "Markdown (*.md);;Plain text (*.txt)",
        )
        if not filename:
            return
        path = Path(filename)
        fmt = "text" if path.suffix.lower() == ".txt" else "markdown"
        try:
            content = self.service.export(doc, fmt)
            path.write_text(content, encoding="utf-8")
            reference_name = (
                self.reference.path.name
                if self.reference and self.reference.path
                else "reference"
            )
            report = path.parent / "corrections_report.md"
            write_corrections_report(
                report,
                self.review_session,
                source_name=doc.source_name,
                reference_name=reference_name,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Export corrected failed", str(exc))
            return
        self.notify(f"Exported {path.name} + {report.name}")
