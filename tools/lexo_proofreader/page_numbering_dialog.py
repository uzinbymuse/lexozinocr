"""Dialog for configuring book page numbering (PDF offset, numeral style, Word position)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .project import PageNumberingConfig, format_page_number

STYLE_ITEMS: list[tuple[str, str]] = [
    ("myanmar", "မြန်မာဂဏန်း (၁၊ ၂၊ ၃...)"),
    ("arabic", "အင်္ဂလိပ်ဂဏန်း (1, 2, 3...)"),
]

POSITION_ITEMS: list[tuple[str, str]] = [
    ("header_center", "Header — ထိပ်အလယ်"),
    ("footer_center", "Footer — အောက်အလယ်"),
    ("header_outer", "Header — ဘယ်/ညာ တစ်လှည့်စီ (စာအုပ်ပုံစံ)"),
    ("footer_outer", "Footer — ဘယ်/ညာ တစ်လှည့်စီ (စာအုပ်ပုံစံ)"),
    ("none", "နံပါတ်မတပ်"),
]


def style_label(style_key: str) -> str:
    for key, label in STYLE_ITEMS:
        if key == style_key:
            return label
    return style_key


def position_label(pos_key: str) -> str:
    for key, label in POSITION_ITEMS:
        if key == pos_key:
            return label
    return pos_key


class PageNumberingDialog(QDialog):
    """Configure PDF-to-printed page offset, numeral style, and Word Header/Footer position."""

    def __init__(
        self,
        config: PageNumberingConfig,
        *,
        total_pdf_pages: int,
        current_pdf_page: int,  # 1-based
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Page Numbering — စာမျက်နှာနံပါတ် သတ်မှတ်ရန်")
        self.setMinimumWidth(520)
        self._total_pdf_pages = max(1, total_pdf_pages)
        self._current_pdf_page = max(1, min(current_pdf_page, self._total_pdf_pages))

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        intro = QLabel(
            "ပုံနှိပ်စာမျက်နှာ ၁ စတင်တဲ့ PDF စာမျက်နှာကို သတ်မှတ်လိုက်တာနဲ့ "
            "နောက်စာမျက်နှာအားလုံးကို အစဉ်အတိုင်း အော်တိုနံပါတ်တပ်ပေးပါမယ်။\n"
            "အခန်းအစ စာမျက်နှာတွေမှာ နံပါတ်ဖျောက်ချင်ရင် Toolbar ပေါ်က '🚫 Hide #' ခလုတ်ကို နှိပ်ထားနိုင်ပါတယ်။"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #374151;")
        layout.addWidget(intro)

        self.enable_cb = QCheckBox("စာမျက်နှာနံပါတ် တပ်မယ် (Enable Page Numbering)")
        # If opening for the first time while disabled, default to checked for convenience
        self.enable_cb.setChecked(True if not config.enabled else config.enabled)
        self.enable_cb.toggled.connect(self._update_preview)
        layout.addWidget(self.enable_cb)

        form = QFormLayout()
        form.setSpacing(10)

        # Start PDF page row + 1-click "Use Current Page" button
        start_pdf_row = QHBoxLayout()
        self.start_pdf_spin = QSpinBox()
        self.start_pdf_spin.setRange(1, self._total_pdf_pages)
        initial_start_pdf = (
            config.start_pdf_page if config.enabled else self._current_pdf_page
        )
        self.start_pdf_spin.setValue(min(initial_start_pdf, self._total_pdf_pages))
        self.start_pdf_spin.setPrefix("PDF Page ")
        self.start_pdf_spin.valueChanged.connect(self._update_preview)

        btn_use_cur = QPushButton(f"လက်ရှိ PDF Page {self._current_pdf_page} မှ စမယ်")
        btn_use_cur.clicked.connect(
            lambda: self.start_pdf_spin.setValue(self._current_pdf_page)
        )
        start_pdf_row.addWidget(self.start_pdf_spin)
        start_pdf_row.addWidget(btn_use_cur)
        start_pdf_row.addStretch()
        form.addRow("စတင်မည့် PDF စာမျက်နှာ:", start_pdf_row)

        self.start_num_spin = QSpinBox()
        self.start_num_spin.setRange(1, 99999)
        self.start_num_spin.setValue(config.start_number)
        self.start_num_spin.valueChanged.connect(self._update_preview)
        form.addRow("စတင်မည့် ပုံနှိပ်နံပါတ်:", self.start_num_spin)

        self.style_combo = QComboBox()
        for key, label in STYLE_ITEMS:
            self.style_combo.addItem(label, key)
        idx = self.style_combo.findData(config.style)
        if idx >= 0:
            self.style_combo.setCurrentIndex(idx)
        self.style_combo.currentIndexChanged.connect(self._update_preview)
        form.addRow("ဂဏန်းပုံစံ:", self.style_combo)

        self.pos_combo = QComboBox()
        for key, label in POSITION_ITEMS:
            self.pos_combo.addItem(label, key)
        pidx = self.pos_combo.findData(config.position)
        if pidx >= 0:
            self.pos_combo.setCurrentIndex(pidx)
        self.pos_combo.currentIndexChanged.connect(self._update_preview)
        form.addRow("Word တွင် ထားမည့်နေရာ:", self.pos_combo)

        layout.addLayout(form)

        # Live preview banner
        self.preview_label = QLabel("")
        self.preview_label.setWordWrap(True)
        self.preview_label.setStyleSheet(
            "background-color: #eff6ff; border: 1px solid #bfdbfe; border-radius: 6px;"
            " padding: 10px; color: #1e40af; font-weight: 500;"
        )
        layout.addWidget(self.preview_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Apply Page Numbers")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._update_preview()

    def build_config(self) -> PageNumberingConfig:
        return PageNumberingConfig(
            enabled=self.enable_cb.isChecked(),
            start_pdf_page=int(self.start_pdf_spin.value()),
            start_number=int(self.start_num_spin.value()),
            style=str(self.style_combo.currentData() or "myanmar"),
            position=str(self.pos_combo.currentData() or "header_center"),
        )

    def _update_preview(self) -> None:
        cfg = self.build_config()
        controls_on = cfg.enabled
        for w in (
            self.start_pdf_spin,
            self.start_num_spin,
            self.style_combo,
            self.pos_combo,
        ):
            w.setEnabled(controls_on)

        if not cfg.enabled or cfg.position == "none":
            self.preview_label.setText("စာမျက်နှာနံပါတ် မတပ်ပါ (Disabled)")
            return

        parts: list[str] = []
        if cfg.start_pdf_page > 1:
            if cfg.start_pdf_page == 2:
                parts.append("PDF 1: အလွတ်")
            else:
                parts.append(f"PDF 1–{cfg.start_pdf_page - 1}: အလွတ်")

        first_str = format_page_number(cfg.start_number, cfg.style)
        parts.append(f"PDF {cfg.start_pdf_page} → {first_str}")

        if cfg.start_pdf_page + 1 <= self._total_pdf_pages:
            second_str = format_page_number(cfg.start_number + 1, cfg.style)
            parts.append(f"PDF {cfg.start_pdf_page + 1} → {second_str}")

        if self._total_pdf_pages > cfg.start_pdf_page + 1:
            last_num = cfg.start_number + (self._total_pdf_pages - cfg.start_pdf_page)
            last_str = format_page_number(last_num, cfg.style)
            parts.append(f"...  PDF {self._total_pdf_pages} → {last_str}")

        self.preview_label.setText("Preview:  " + "  |  ".join(parts))
