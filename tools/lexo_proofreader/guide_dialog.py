"""In-App Burmese User Guide dialog rendered directly from README.md."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


def load_guide_markdown() -> str:
    """Load the bundled Burmese guide README.md (always in sync with the repo docs)."""
    readme = Path(__file__).resolve().parent / "README.md"
    if readme.is_file():
        return readme.read_text(encoding="utf-8")
    return (
        "# Lexo Proofreader လမ်းညွှန်\n\n"
        "- `Ctrl+N`: PDF + OCR ဖိုင်နှစ်ခု Import လုပ်ရန်\n"
        "- `Ctrl+Shift+O`: လုပ်လက်စ Project များ ဖွင့်ရန်\n"
        "- `Ctrl+1` – `Ctrl+9`: မှတ်ထားသော Quick Style Presets သုံးရန်\n"
        "- `Ctrl+E`: Word (`.docx`) Export ထုတ်ရန်\n"
    )


class InAppGuideDialog(QDialog):
    """Readable in-app Burmese manual with Pyidaungsu typography."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("📖 Lexo Proofreader — အသုံးပြုနည်း လမ်းညွှန် (In-App Guide)")
        self.resize(820, 680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setFont(QFont("Pyidaungsu", 11))
        self.browser.setStyleSheet(
            "QTextBrowser { background-color: #ffffff; color: #111827;"
            " border: 1px solid #d1d5db; border-radius: 6px; padding: 14px; }"
        )
        self.browser.document().setDefaultStyleSheet(
            "body { font-family: 'Pyidaungsu', 'Noto Sans Myanmar', sans-serif; line-height: 1.5; }"
            "h1 { color: #1e3a8a; font-size: 18pt; margin-bottom: 8px; }"
            "h2 { color: #1d4ed8; font-size: 14pt; margin-top: 14px; margin-bottom: 6px; }"
            "h3 { color: #374151; font-size: 12pt; margin-top: 10px; }"
            "code { background-color: #f3f4f6; padding: 1px 4px; border-radius: 3px; }"
            "table { border-collapse: collapse; margin-top: 8px; }"
            "th, td { border: 1px solid #d1d5db; padding: 5px 10px; }"
            "th { background-color: #f8fafc; }"
        )
        self.browser.setMarkdown(load_guide_markdown())
        layout.addWidget(self.browser, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton("Close (ပိတ်ရန်)")
        btn_close.setDefault(True)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)
