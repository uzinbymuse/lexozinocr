"""Optional on-demand auto-installer dialog for Lexo OCR App (pip install lexo)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def _console_python_executable() -> str:
    """Return python.exe (not pythonw.exe) so pip output streams cleanly into QProcess."""
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "pythonw.exe":
        py = exe.with_name("python.exe")
        if py.is_file():
            return str(py)
    return str(exe)


class LexoInstallDialog(QDialog):
    """Non-blocking dialog that runs `pip install lexo` with live output."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Installing Lexo OCR App...")
        self.setMinimumSize(560, 360)
        self.installed_ok = False

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self._status = QLabel("Lexo OCR App ကို အလိုအလျောက် Install လုပ်နေပါတယ်... ခဏစောင့်ပေးပါ။")
        self._status.setStyleSheet("font-weight: 600; color: #1e40af;")
        layout.addWidget(self._status)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        layout.addWidget(self._progress)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setStyleSheet(
            "QPlainTextEdit { background: #111827; color: #e5e7eb;"
            " font-family: Consolas, monospace; font-size: 11px; border-radius: 5px; }"
        )
        layout.addWidget(self._log, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.clicked.connect(self._on_cancel_or_close)
        btn_row.addWidget(self._btn_cancel)
        layout.addLayout(btn_row)

        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._on_output)
        self._proc.finished.connect(self._on_finished)

        py_exe = _console_python_executable()
        self._log.appendPlainText(f"> {py_exe} -m pip install lexo\n")
        self._proc.start(py_exe, ["-m", "pip", "install", "lexo"])

    def _on_output(self) -> None:
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if raw:
            self._log.insertPlainText(raw)
            self._log.verticalScrollBar().setValue(self._log.verticalScrollBar().maximum())

    def _on_finished(self, exit_code: int, _exit_status) -> None:
        self._progress.setRange(0, 1)
        self._progress.setValue(1)
        if exit_code == 0:
            importlib.invalidate_caches()
            self.installed_ok = True
            self._status.setText("✓ Lexo OCR App Install ပြီးပါပြီ! Lexo GUI ကို ဖွင့်ပေးပါမယ်။")
            self._status.setStyleSheet("font-weight: 600; color: #059669;")
            self._btn_cancel.setText("Open Lexo GUI")
            self.accept()
        else:
            self._status.setText(
                "Install မအောင်မြင်ပါ (အင်တာနက်ချိတ်ဆက်မှုကို စစ်ဆေးပြီး ပြန်စမ်းနိုင်ပါတယ်)။"
            )
            self._status.setStyleSheet("font-weight: 600; color: #dc2626;")
            self._btn_cancel.setText("Close")

    def _on_cancel_or_close(self) -> None:
        if self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(2000)
        self.reject()
