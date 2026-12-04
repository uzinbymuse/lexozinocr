"""Safe batch Header/Footer cleaner for scanned Myanmar book OCR pages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .project import ProofreadProject

# Standalone Myanmar/Arabic page number line (includes common OCR ဝ for ၀)
_PAGE_NUM_LINE_RE = re.compile(
    r"^[\s\-—–_•·\[\]\(\)။၊\.။]*(?:Page|P\.?|စာ|စာမျက်နှာ)?[\s\-—–:\.]*"
    r"[၀-၉ဝ0-9]{1,5}"
    r"[\s\-—–_•·\[\]\(\)။၊\.]*$",
    re.IGNORECASE,
)

# Leading or trailing page number tokens (for combined lines like "၂၀ ရူပသိဒ္ဓိဂဏ္ဌိ")
_EDGE_NUM_RE = re.compile(
    r"(?:^[\s\-—–\[\]\(\)။၊]*[၀-၉ဝ0-9]{1,5}[\s\-—–\[\]\(\)။၊]+)"
    r"|(?:[\s\-—–\[\]\(\)။၊]+[၀-၉ဝ0-9]{1,5}[\s\-—–\[\]\(\)။၊]*$)"
)

_WS_RE = re.compile(r"\s+")


@dataclass
class CleanRules:
    """Rules controlling which top/bottom lines are removed per page."""

    start_slot: int = 1  # 1-based inclusive
    end_slot: int = 1  # 1-based inclusive
    header_phrases: list[str] = field(default_factory=list)
    remove_top_page_numbers: bool = True
    remove_bottom_page_numbers: bool = False
    allow_combined_num_header: bool = True
    top_scan_lines: int = 3
    bottom_scan_lines: int = 2


def _normalize_text(text: str) -> str:
    return _WS_RE.sub("", text).strip().lower()


def is_page_number_line(text: str) -> bool:
    """Return True if the line consists solely of a page number (Myanmar or Arabic)."""
    stripped = text.strip()
    if not stripped or len(stripped) > 20:
        return False
    # Reject lone Myanmar letter ဝ (only treat ဝ as zero when paired with real digits)
    if stripped == "ဝ":
        return False
    return bool(_PAGE_NUM_LINE_RE.match(stripped))


def matches_header_phrase(
    line: str,
    phrases: list[str],
    *,
    allow_combined_num: bool = True,
) -> bool:
    """Return True if line matches any configured running header phrase."""
    stripped = line.strip()
    if not stripped or not phrases:
        return False
    norm_line = _normalize_text(stripped)
    stripped_no_num = _EDGE_NUM_RE.sub("", stripped).strip() if allow_combined_num else stripped
    norm_no_num = _normalize_text(stripped_no_num)

    for phrase in phrases:
        norm_p = _normalize_text(phrase)
        if not norm_p:
            continue
        if norm_line == norm_p or (allow_combined_num and norm_no_num == norm_p):
            return True
    return False


@dataclass(frozen=True)
class _VisualLine:
    start_pos: int  # Document char offset of line start
    end_pos: int  # Document char offset of line end (excluding trailing separator)
    full_end_pos: int  # End offset including trailing separator/block newline if present
    text: str


def _extract_visual_lines(doc: QTextDocument) -> list[_VisualLine]:
    """Extract every visual line (handling both QTextBlock paragraphs and <br/> U+2028)."""
    lines: list[_VisualLine] = []
    block = doc.begin()
    total_chars = doc.characterCount()

    while block.isValid():
        b_pos = block.position()
        b_text = block.text()
        next_block = block.next()

        parts = b_text.split("\u2028")
        offset = 0
        for idx, part in enumerate(parts):
            start = b_pos + offset
            end = start + len(part)
            is_last_in_block = idx == len(parts) - 1
            if not is_last_in_block:
                full_end = end + 1  # consume the \u2028 line break
            elif next_block.isValid():
                full_end = min(end + 1, total_chars - 1)  # consume block separator
            else:
                full_end = end
            lines.append(
                _VisualLine(
                    start_pos=start,
                    end_pos=end,
                    full_end_pos=full_end,
                    text=part,
                )
            )
            offset += len(part) + 1
        block = next_block
    return lines


def clean_page_html(html_text: str, rules: CleanRules) -> tuple[str, list[str]]:
    """Remove matching top/bottom header or page-number lines while preserving rich formatting.

    Returns (cleaned_html, list_of_removed_line_texts).
    """
    doc = QTextDocument()
    doc.setHtml(html_text or "")
    lines = _extract_visual_lines(doc)
    if not lines:
        return html_text, []

    non_empty_indices = [i for i, ln in enumerate(lines) if ln.text.strip()]
    if not non_empty_indices:
        return html_text, []

    to_remove: set[int] = set()

    # Check top N non-empty lines
    top_candidates = non_empty_indices[: max(0, rules.top_scan_lines)]
    for idx in top_candidates:
        txt = lines[idx].text.strip()
        if (rules.remove_top_page_numbers and is_page_number_line(txt)) or (
            rules.header_phrases
            and matches_header_phrase(
                txt,
                rules.header_phrases,
                allow_combined_num=rules.allow_combined_num_header,
            )
        ):
            to_remove.add(idx)

    # Check bottom N non-empty lines (only for standalone bottom page numbers)
    if rules.remove_bottom_page_numbers and rules.bottom_scan_lines > 0:
        bottom_candidates = non_empty_indices[-rules.bottom_scan_lines :]
        for idx in bottom_candidates:
            txt = lines[idx].text.strip()
            if is_page_number_line(txt):
                to_remove.add(idx)

    if not to_remove:
        return html_text, []

    removed_texts = [lines[i].text.strip() for i in sorted(to_remove)]

    # Delete from bottom to top so earlier character offsets remain valid
    cursor = QTextCursor(doc)
    cursor.beginEditBlock()
    for idx in sorted(to_remove, reverse=True):
        ln = lines[idx]
        start = ln.start_pos
        end = ln.full_end_pos
        # If deleting the very last line of the document, consume the preceding separator instead
        if end == ln.end_pos and start > 0:
            start -= 1
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
    cursor.endEditBlock()

    return doc.toHtml(), removed_texts


class CleanHeadersDialog(QDialog):
    """Interactive dialog to preview and batch-clean running headers & page-number lines."""

    def __init__(
        self,
        project: ProofreadProject,
        *,
        initial_phrase: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("🧹 Clean Headers / Footers — တစ်အုပ်လုံး Header ရှင်းရန်")
        self.setMinimumSize(640, 540)
        self._project = project
        self.cleaned_pages_count = 0
        self.cleaned_lines_count = 0

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "စာမျက်နှာတိုင်းရဲ့ ထိပ်ဆုံး (၁–၃ လိုင်း) ထဲမှာ ပါနေတဲ့ စာအုပ်ခေါင်းစီး Header နဲ့ "
            "စာမျက်နှာနံပါတ်သီးသန့်လိုင်းတွေကိုပဲ ဘေးကင်းစွာ ရှင်းပေးပါမယ် "
            "(စာကိုယ်အလယ်ထဲက စာသားတွေကို လုံးဝ မထိပါဘူး)။"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #374151;")
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(8)

        # Page range
        total = max(1, project.page_count)
        default_start = project.numbering_start_slot() or 1
        range_row = QHBoxLayout()
        self.start_spin = QSpinBox()
        self.start_spin.setRange(1, total)
        self.start_spin.setValue(min(default_start, total))
        self.start_spin.setPrefix("Page ")

        self.end_spin = QSpinBox()
        self.end_spin.setRange(1, total)
        self.end_spin.setValue(total)
        self.end_spin.setPrefix("Page ")

        range_row.addWidget(self.start_spin)
        range_row.addWidget(QLabel(" မှ "))
        range_row.addWidget(self.end_spin)
        range_row.addWidget(QLabel(" အထိ"))
        range_row.addStretch()
        form.addRow("ရှင်းမည့် စာမျက်နှာ:", range_row)

        # Header phrases
        self.phrases_edit = QPlainTextEdit()
        self.phrases_edit.setFixedHeight(78)
        self.phrases_edit.setPlaceholderText(
            "ဖျက်လိုသော Header စာသားများ ထည့်ပါ (တစ်ကြောင်းလျှင် တစ်ခု)\n"
            "ဥပမာ -\n"
            "ရူပသိဒ္ဓိဂဏ္ဌိ"
        )
        if initial_phrase.strip():
            self.phrases_edit.setPlainText(initial_phrase.strip())
        form.addRow("Header စာသားများ:", self.phrases_edit)

        self.top_num_cb = QCheckBox(
            "ထိပ်ဆုံး (၁–၃ လိုင်း) မှ စာမျက်နှာနံပါတ်သီးသန့်လိုင်းများ ဖျက်မယ် (ဥပမာ - ၂၀, ၂၁, 20)"
        )
        self.top_num_cb.setChecked(True)
        form.addRow("", self.top_num_cb)

        self.combined_cb = QCheckBox(
            "နံပါတ်နှင့် Header တွဲနေသောလိုင်းများပါ ဖျက်မယ် (ဥပမာ - ၂၀ ရူပသိဒ္ဓိဂဏ္ဌိ)"
        )
        self.combined_cb.setChecked(True)
        form.addRow("", self.combined_cb)

        self.bottom_num_cb = QCheckBox(
            "အောက်ဆုံး (၁–၂ လိုင်း) မှ စာမျက်နှာနံပါတ်သီးသန့်လိုင်းများ ဖျက်မယ်"
        )
        self.bottom_num_cb.setChecked(False)
        form.addRow("", self.bottom_num_cb)

        layout.addLayout(form)

        # Preview section
        preview_header = QHBoxLayout()
        self.summary_label = QLabel(
            "🔍 'Preview (စစ်ကြည့်မယ်)' ကို အရင်နှိပ်ပြီး ဖျက်မည့်လိုင်းများကို စစ်ကြည့်နိုင်ပါတယ်။"
        )
        self.summary_label.setStyleSheet("color: #1e40af; font-weight: 600;")
        btn_preview = QPushButton("🔍 Preview (စစ်ကြည့်မယ်)")
        btn_preview.clicked.connect(self._run_preview)
        preview_header.addWidget(self.summary_label, 1)
        preview_header.addWidget(btn_preview)
        layout.addLayout(preview_header)

        self.preview_list = QListWidget()
        self.preview_list.setStyleSheet(
            "QListWidget { border: 1px solid #d1d5db; border-radius: 6px; font-size: 12px; }"
        )
        layout.addWidget(self.preview_list, 1)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)

        self.btn_clean = QPushButton("🧹 Clean All (အားလုံးရှင်းမယ်)")
        self.btn_clean.setStyleSheet(
            "QPushButton { background-color: #dc2626; color: #ffffff; font-weight: 600;"
            " padding: 6px 14px; border-radius: 5px; }"
            "QPushButton:hover { background-color: #b91c1c; }"
        )
        self.btn_clean.clicked.connect(self._apply_clean)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_clean)
        layout.addLayout(btn_row)

    def _build_rules(self) -> CleanRules:
        start = int(self.start_spin.value())
        end = int(self.end_spin.value())
        if start > end:
            start, end = end, start
        phrases = [
            line.strip()
            for line in self.phrases_edit.toPlainText().splitlines()
            if line.strip()
        ]
        return CleanRules(
            start_slot=start,
            end_slot=end,
            header_phrases=phrases,
            remove_top_page_numbers=self.top_num_cb.isChecked(),
            remove_bottom_page_numbers=self.bottom_num_cb.isChecked(),
            allow_combined_num_header=self.combined_cb.isChecked(),
        )

    def _run_preview(self) -> None:
        rules = self._build_rules()
        self.preview_list.clear()
        matched_pages = 0
        matched_lines = 0

        for slot in range(rules.start_slot, rules.end_slot + 1):
            state = self._project.pages.get(slot)
            if state is None or state.excluded:
                continue
            _cleaned, removed = clean_page_html(state.html, rules)
            if removed:
                matched_pages += 1
                matched_lines += len(removed)
                if self.preview_list.count() < 200:
                    joined = "  |  ".join(f'"{r}"' for r in removed)
                    self.preview_list.addItem(
                        QListWidgetItem(f"Page {slot}:  {joined}")
                    )

        if matched_pages == 0:
            self.summary_label.setText("ကိုက်ညီသော Header / နံပါတ်လိုင်း မတွေ့ပါ။")
        else:
            extra = " (ပထမ 200 မျက်နှာကို ပြထားပါသည်)" if matched_pages > 200 else ""
            self.summary_label.setText(
                f"စုစုပေါင်း {matched_pages} မျက်နှာ မှ {matched_lines} လိုင်း ဖျက်ပါမယ်{extra}"
            )

    def _apply_clean(self) -> None:
        rules = self._build_rules()
        pending: list[tuple[int, str, list[str]]] = []
        total_lines = 0

        for slot in range(rules.start_slot, rules.end_slot + 1):
            state = self._project.pages.get(slot)
            if state is None or state.excluded:
                continue
            cleaned_html, removed = clean_page_html(state.html, rules)
            if removed:
                pending.append((slot, cleaned_html, removed))
                total_lines += len(removed)

        if not pending:
            QMessageBox.information(
                self, "Header ရှင်းရန်", "ကိုက်ညီသော Header / နံပါတ်လိုင်း မတွေ့ပါ။"
            )
            return

        ans = QMessageBox.question(
            self,
            "အတည်ပြုရန်",
            f"စာမျက်နှာ {len(pending)} မျက်နှာ မှ စုစုပေါင်း {total_lines} လိုင်း ကို ဖျက်မှာ သေချာပါသလား?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        for slot, cleaned_html, _removed in pending:
            self._project.pages[slot].html = cleaned_html

        self.cleaned_pages_count = len(pending)
        self.cleaned_lines_count = total_lines
        self.accept()
