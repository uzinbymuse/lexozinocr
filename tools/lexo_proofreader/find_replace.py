"""Find & Replace dialog for current page and entire book."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class FindReplaceDialog(QDialog):
    """Non-modal Find & Replace dialog supporting single-page and whole-book replace."""

    find_next_requested = Signal(str, bool)
    find_prev_requested = Signal(str, bool)
    replace_one_requested = Signal(str, str, bool)
    replace_page_requested = Signal(str, str, bool)
    replace_all_pages_requested = Signal(str, str, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Find & Replace (ရှာဖွေ / အစားထိုး)")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        grid = QGridLayout()
        grid.addWidget(QLabel("ရှာရန် (Find):"), 0, 0)
        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("ရှာလိုသော စာသား...")
        grid.addWidget(self.find_input, 0, 1)

        grid.addWidget(QLabel("အစားထိုးရန် (Replace):"), 1, 0)
        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText("အစားထိုးလိုသော စာသား...")
        grid.addWidget(self.replace_input, 1, 1)

        self.match_case = QCheckBox("Match case (အကြီး/အသေး တိကျစွာ)")
        grid.addWidget(self.match_case, 2, 1)
        layout.addLayout(grid)

        row1 = QHBoxLayout()
        btn_prev = QPushButton("Previous")
        btn_next = QPushButton("Find Next")
        btn_next.setDefault(True)
        btn_replace = QPushButton("Replace")
        row1.addWidget(btn_prev)
        row1.addWidget(btn_next)
        row1.addWidget(btn_replace)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        btn_replace_page = QPushButton("Replace All (ဒီစာမျက်နှာ)")
        btn_replace_book = QPushButton("Replace All (တစ်အုပ်လုံး)")
        btn_replace_book.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; font-weight: 600;"
            " padding: 5px 10px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
        )
        row2.addWidget(btn_replace_page)
        row2.addWidget(btn_replace_book)
        layout.addLayout(row2)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #4b5563; font-size: 12px;")
        layout.addWidget(self.status_label)

        btn_prev.clicked.connect(
            lambda: self.find_prev_requested.emit(
                self.find_input.text(), self.match_case.isChecked()
            )
        )
        btn_next.clicked.connect(
            lambda: self.find_next_requested.emit(
                self.find_input.text(), self.match_case.isChecked()
            )
        )
        btn_replace.clicked.connect(
            lambda: self.replace_one_requested.emit(
                self.find_input.text(),
                self.replace_input.text(),
                self.match_case.isChecked(),
            )
        )
        btn_replace_page.clicked.connect(
            lambda: self.replace_page_requested.emit(
                self.find_input.text(),
                self.replace_input.text(),
                self.match_case.isChecked(),
            )
        )
        btn_replace_book.clicked.connect(
            lambda: self.replace_all_pages_requested.emit(
                self.find_input.text(),
                self.replace_input.text(),
                self.match_case.isChecked(),
            )
        )

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)
