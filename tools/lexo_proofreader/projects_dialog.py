"""Recent Projects / Project Manager dialog for quickly resuming ongoing work."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .project import (
    PROJECT_EXTENSION,
    RecentProjectEntry,
    load_recent_projects,
    remove_recent_project,
)


class ProjectsManagerDialog(QDialog):
    """Shows ongoing/recent proofreading projects with progress for 1-click resume."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Projects — လုပ်လက်စ Project များ")
        self.setMinimumSize(620, 420)
        self.selected_project_path: Path | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        header = QLabel(
            "လုပ်လက်စ Project တစ်ခုကို Double-click နှိပ်ပြီး ချက်ချင်း ပြန်ဆက်လုပ်နိုင်ပါတယ်။"
        )
        header.setStyleSheet("color: #374151; font-size: 13px;")
        layout.addWidget(header)

        self._list = QListWidget(self)
        self._list.setAlternatingRowColors(True)
        self._list.setStyleSheet(
            "QListWidget { border: 1px solid #d1d5db; border-radius: 6px; padding: 4px; }"
            "QListWidget::item { padding: 10px; border-bottom: 1px solid #e5e7eb; }"
            "QListWidget::item:selected { background-color: #dbeafe; color: #1e3a8a; }"
        )
        self._list.itemDoubleClicked.connect(self._open_selected)
        layout.addWidget(self._list, 1)

        btn_row = QHBoxLayout()
        btn_browse = QPushButton("📂 Browse (.lexoproof.json)...")
        btn_browse.clicked.connect(self._browse_project_file)

        btn_remove = QPushButton("Remove from List")
        btn_remove.clicked.connect(self._remove_selected)

        btn_row.addWidget(btn_browse)
        btn_row.addWidget(btn_remove)
        btn_row.addStretch()

        btn_cancel = QPushButton("Close")
        btn_cancel.clicked.connect(self.reject)

        self._btn_open = QPushButton("▶ Open Selected Project")
        self._btn_open.setDefault(True)
        self._btn_open.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: #ffffff; font-weight: 600;"
            " padding: 6px 14px; border-radius: 5px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
        )
        self._btn_open.clicked.connect(self._open_selected)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self._btn_open)
        layout.addLayout(btn_row)

        self._populate()

    def _populate(self) -> None:
        self._list.clear()
        entries = load_recent_projects(only_existing=False)
        if not entries:
            placeholder = QListWidgetItem(
                "လုပ်လက်စ Project မရှိသေးပါ။ 'Browse' သို့မဟုတ် 'Import PDF + OCR' ဖြင့် စတင်နိုင်ပါတယ်။"
            )
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(placeholder)
            self._btn_open.setEnabled(False)
            return

        for entry in entries:
            self._list.addItem(self._make_item(entry))
        self._list.setCurrentRow(0)
        self._btn_open.setEnabled(True)

    @staticmethod
    def _make_item(entry: RecentProjectEntry) -> QListWidgetItem:
        exists_tag = "" if entry.exists() else " [ဖိုင်မတွေ့ပါ]"
        updated = entry.updated_at.replace("T", " ") if entry.updated_at else "-"
        pct = (
            int(round((entry.done_count / entry.page_count) * 100))
            if entry.page_count > 0
            else 0
        )
        text = (
            f"📘 {entry.name}{exists_tag}\n"
            f"    Progress: {entry.done_count} / {entry.page_count} pages ({pct}%)"
            f"  ·  Last Page: {entry.current_page + 1}"
            f"  ·  Saved: {updated}\n"
            f"    {entry.project_path}"
        )
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, entry.project_path)
        return item

    def _open_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        raw_path = item.data(Qt.ItemDataRole.UserRole)
        if not raw_path:
            return
        path = Path(str(raw_path))
        if not path.is_file():
            QMessageBox.warning(
                self,
                "Project ဖိုင် မတွေ့ပါ",
                f"ဒီ Project ဖိုင် မရှိတော့ပါ:\n{path}\n\n"
                "နေရာရွှေ့ထားရင် 'Browse' ခလုတ်နဲ့ ပြန်ရှာဖွင့်နိုင်ပါတယ်။",
            )
            return
        self.selected_project_path = path
        self.accept()

    def _browse_project_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Open Proofread Project",
            "",
            f"Lexo Proofread Project (*{PROJECT_EXTENSION});;JSON Files (*.json)",
        )
        if not path_str:
            return
        self.selected_project_path = Path(path_str)
        self.accept()

    def _remove_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        raw_path = item.data(Qt.ItemDataRole.UserRole)
        if not raw_path:
            return
        remove_recent_project(str(raw_path))
        self._populate()
