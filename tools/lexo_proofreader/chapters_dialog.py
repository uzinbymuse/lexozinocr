"""Chapter Header Manager dialog: mark chapter starts and Word running header titles."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .project import ProofreadProject


class ChapterHeaderDialog(QDialog):
    """Set/clear chapter title on the current page and browse all chapters in the book."""

    def __init__(
        self,
        project: ProofreadProject,
        *,
        current_slot_0: int,
        initial_title: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("📖 Chapter Headers — အခန်းခေါင်းစီး & Word Header သတ်မှတ်ရန်")
        self.setMinimumSize(580, 440)
        self._project = project
        self._current_slot_0 = current_slot_0
        self.jump_to_slot_0: int | None = None
        self.changed = False

        state = project.page_state(current_slot_0)
        slot_num = current_slot_0 + 1
        printed = project.formatted_number_for_slot(current_slot_0)
        page_label = f"Page {slot_num}" + (f" [{printed}]" if printed else "")

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "အခန်းတစ်ခန်းရဲ့ အစစာမျက်နှာမှာ အခန်းအမည် သတ်မှတ်လိုက်တာနဲ့ "
            "နောက်စာမျက်နှာတွေအားလုံးရဲ့ Word Header မှာ အဲဒီအခန်းအမည်ကို အလိုအလျောက် ထည့်ပေးပါမယ် "
            "(နောက်အခန်းအသစ် မစမချင်း ဆက်ပါသွားပါမယ်)။"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #374151;")
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(8)

        cur_lbl = QLabel(f"<b>{page_label}</b>")
        form.addRow("လက်ရှိ စာမျက်နှာ:", cur_lbl)

        self.title_edit = QLineEdit(state.chapter_title or initial_title)
        self.title_edit.setPlaceholderText("ဥပမာ - သညာဝိဓာန အခန်း၊ ရူပသိဒ္ဓိဂဏ္ဌိ...")
        form.addRow("အခန်းခေါင်းစီး (Word Header):", self.title_edit)

        self.hide_first_cb = QCheckBox(
            "ဒီအခန်းအစ စာမျက်နှာမှာ Header နဲ့ စာမျက်နှာနံပါတ် ဖျောက်ထားမယ် (နောက်စာမျက်နှာမှ စပြမယ်)"
        )
        # Default to checked when setting a brand-new chapter title
        self.hide_first_cb.setChecked(
            True if not state.chapter_title else state.hide_page_number
        )
        form.addRow("", self.hide_first_cb)

        layout.addLayout(form)

        cur_btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 Set Chapter Start (ဒီစာမျက်နှာမှာ သတ်မှတ်မယ်)")
        btn_save.setDefault(True)
        btn_save.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: #ffffff; font-weight: 600;"
            " padding: 6px 12px; border-radius: 5px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
        )
        btn_save.clicked.connect(self._save_current_chapter)

        btn_clear = QPushButton("Clear This Page")
        btn_clear.setEnabled(bool(state.chapter_title))
        btn_clear.clicked.connect(self._clear_current_chapter)

        cur_btn_row.addWidget(btn_save)
        cur_btn_row.addWidget(btn_clear)
        cur_btn_row.addStretch()
        layout.addLayout(cur_btn_row)

        list_lbl = QLabel("မှတ်ထားသော အခန်းများ (Double-click နှိပ်၍ ထိုစာမျက်နှာသို့ တန်းသွားနိုင်သည်):")
        list_lbl.setStyleSheet("font-weight: 600; color: #374151; margin-top: 6px;")
        layout.addWidget(list_lbl)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._jump_to_selected)
        layout.addWidget(self._list, 1)

        bottom_row = QHBoxLayout()
        btn_jump = QPushButton("▶ Go to Selected Chapter")
        btn_jump.clicked.connect(self._jump_to_selected)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        bottom_row.addWidget(btn_jump)
        bottom_row.addStretch()
        bottom_row.addWidget(btn_close)
        layout.addLayout(bottom_row)

        self._populate_chapters()

    def _populate_chapters(self) -> None:
        self._list.clear()
        chapters = self._project.chapters()
        if not chapters:
            empty = QListWidgetItem("အခန်းခေါင်းစီး မသတ်မှတ်ရသေးပါ။")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list.addItem(empty)
            return

        for slot, title in chapters:
            printed = self._project.formatted_number_for_slot(slot - 1)
            badge = f" [{printed}]" if printed else ""
            item = QListWidgetItem(f"📖  Page {slot}{badge}  —  {title}")
            item.setData(Qt.ItemDataRole.UserRole, slot - 1)
            self._list.addItem(item)

    def _save_current_chapter(self) -> None:
        title = self.title_edit.text().strip()
        state = self._project.page_state(self._current_slot_0)
        state.chapter_title = title
        if title:
            state.hide_page_number = self.hide_first_cb.isChecked()
        self.changed = True
        self.accept()

    def _clear_current_chapter(self) -> None:
        state = self._project.page_state(self._current_slot_0)
        state.chapter_title = ""
        self.changed = True
        self.accept()

    def _jump_to_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        slot_0 = item.data(Qt.ItemDataRole.UserRole)
        if slot_0 is not None:
            self.jump_to_slot_0 = int(slot_0)
            self.accept()
