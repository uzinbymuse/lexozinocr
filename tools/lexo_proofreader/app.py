"""Application entry point for Lexo Proofreader."""

from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .main_window import DEFAULT_FONT_FAMILY, ProofreaderMainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Lexo Proofreader")
    app.setFont(QFont(DEFAULT_FONT_FAMILY, 10))
    window = ProofreaderMainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
