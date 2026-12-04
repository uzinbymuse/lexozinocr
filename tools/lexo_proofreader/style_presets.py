"""Saved Style / Header Presets store and management dialogs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ALIGN_OPTIONS: list[tuple[str, str]] = [
    ("left", "Left (ဘယ်)"),
    ("center", "Center (အလယ်)"),
    ("right", "Right (ညာ)"),
    ("justify", "Justify (ဘောင်ညှိ)"),
]

HEADING_OPTIONS: list[tuple[int, str]] = [
    (0, "Normal (စာကိုယ်)"),
    (1, "Heading 1 (ခေါင်းစီးကြီး)"),
    (2, "Heading 2 (ခေါင်းစီးလတ်)"),
    (3, "Heading 3 (ခေါင်းစီးငယ်)"),
]

QT_ALIGN_FROM_KEY = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
    "justify": Qt.AlignmentFlag.AlignJustify,
}


@dataclass
class StylePreset:
    """Reusable paragraph/header style preset."""

    name: str
    heading_level: int = 0  # 0=Normal, 1..3=Heading 1..3
    font_family: str = "Pyidaungsu"
    font_size_pt: float = 12.0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    alignment: str = "left"  # left, center, right, justify

    def summary(self) -> str:
        h = f"H{self.heading_level}" if self.heading_level > 0 else "Normal"
        flags = []
        if self.bold:
            flags.append("B")
        if self.italic:
            flags.append("I")
        if self.underline:
            flags.append("U")
        flag_str = "/".join(flags) if flags else "Regular"
        return (
            f"{h} · {self.font_family} {self.font_size_pt:g}pt · "
            f"{flag_str} · {self.alignment.capitalize()}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "heading_level": self.heading_level,
            "font_family": self.font_family,
            "font_size_pt": self.font_size_pt,
            "bold": self.bold,
            "italic": self.italic,
            "underline": self.underline,
            "alignment": self.alignment,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StylePreset | None:
        name = str(data.get("name", "")).strip()
        if not name:
            return None
        align = str(data.get("alignment", "left")).lower()
        if align not in QT_ALIGN_FROM_KEY:
            align = "left"
        return cls(
            name=name,
            heading_level=max(0, min(3, int(data.get("heading_level", 0)))),
            font_family=str(data.get("font_family", "Pyidaungsu")) or "Pyidaungsu",
            font_size_pt=max(6.0, float(data.get("font_size_pt", 12.0))),
            bold=bool(data.get("bold", False)),
            italic=bool(data.get("italic", False)),
            underline=bool(data.get("underline", False)),
            alignment=align,
        )


def default_style_presets() -> list[StylePreset]:
    """Built-in Myanmar book proofreading presets."""
    return [
        StylePreset(
            name="အခန်းခေါင်းစီး (H1)",
            heading_level=1,
            font_family="Pyidaungsu",
            font_size_pt=18.0,
            bold=True,
            alignment="center",
        ),
        StylePreset(
            name="ခေါင်းစီးခွဲ (H2)",
            heading_level=2,
            font_family="Pyidaungsu",
            font_size_pt=15.0,
            bold=True,
            alignment="center",
        ),
        StylePreset(
            name="ခေါင်းစီးငယ် (H3)",
            heading_level=3,
            font_family="Pyidaungsu",
            font_size_pt=13.0,
            bold=True,
            alignment="left",
        ),
        StylePreset(
            name="ပါဠိ / ဂါထာ",
            heading_level=0,
            font_family="Pyidaungsu",
            font_size_pt=12.0,
            bold=True,
            alignment="center",
        ),
        StylePreset(
            name="စာကိုယ် (Justify)",
            heading_level=0,
            font_family="Pyidaungsu",
            font_size_pt=12.0,
            bold=False,
            alignment="justify",
        ),
    ]


def _styles_file() -> Path:
    cfg_dir = Path(user_config_dir("LexoProofreader", appauthor=False))
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "styles.json"


def load_style_presets() -> list[StylePreset]:
    """Load saved style presets (or defaults on first launch)."""
    try:
        path = _styles_file()
        if not path.exists():
            return default_style_presets()
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return default_style_presets()
        presets = [
            p for item in raw if isinstance(item, dict) and (p := StylePreset.from_dict(item))
        ]
        return presets if presets else default_style_presets()
    except (OSError, json.JSONDecodeError):
        return default_style_presets()


def save_style_presets(presets: list[StylePreset]) -> None:
    """Persist style presets to user config."""
    try:
        path = _styles_file()
        payload = [p.to_dict() for p in presets]
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


class StylePresetEditDialog(QDialog):
    """Create or edit a single StylePreset."""

    def __init__(
        self,
        preset: StylePreset | None = None,
        *,
        title: str = "Save Style Preset — စတိုင်အသစ် မှတ်ရန်",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        base = preset or StylePreset(name="")

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.name_edit = QLineEdit(base.name)
        self.name_edit.setPlaceholderText("ဥပမာ - သုတ်နက်၊ အဖွင့်ခေါင်းစီး၊ ဂါထာ...")
        form.addRow("Style အမည်:", self.name_edit)

        self.heading_combo = QComboBox()
        for level, label in HEADING_OPTIONS:
            self.heading_combo.addItem(label, level)
        hidx = self.heading_combo.findData(base.heading_level)
        if hidx >= 0:
            self.heading_combo.setCurrentIndex(hidx)
        form.addRow("Heading Level:", self.heading_combo)

        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(base.font_family))
        self.font_combo.setEditText(base.font_family)
        form.addRow("Font:", self.font_combo)

        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(6.0, 72.0)
        self.size_spin.setSingleStep(0.5)
        self.size_spin.setValue(base.font_size_pt)
        self.size_spin.setSuffix(" pt")
        form.addRow("Size:", self.size_spin)

        style_row = QHBoxLayout()
        self.bold_cb = QCheckBox("Bold")
        self.bold_cb.setChecked(base.bold)
        self.italic_cb = QCheckBox("Italic")
        self.italic_cb.setChecked(base.italic)
        self.underline_cb = QCheckBox("Underline")
        self.underline_cb.setChecked(base.underline)
        style_row.addWidget(self.bold_cb)
        style_row.addWidget(self.italic_cb)
        style_row.addWidget(self.underline_cb)
        style_row.addStretch()
        form.addRow("Format:", style_row)

        self.align_combo = QComboBox()
        for key, label in ALIGN_OPTIONS:
            self.align_combo.addItem(label, key)
        aidx = self.align_combo.findData(base.alignment)
        if aidx >= 0:
            self.align_combo.setCurrentIndex(aidx)
        form.addRow("Alignment:", self.align_combo)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Save Style")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_and_accept(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "အမည်ထည့်ပါ", "Style အမည်ကို ထည့်ပေးပါ။")
            return
        self.accept()

    def build_preset(self) -> StylePreset:
        return StylePreset(
            name=self.name_edit.text().strip(),
            heading_level=int(self.heading_combo.currentData() or 0),
            font_family=self.font_combo.currentText().strip() or "Pyidaungsu",
            font_size_pt=float(self.size_spin.value()),
            bold=self.bold_cb.isChecked(),
            italic=self.italic_cb.isChecked(),
            underline=self.underline_cb.isChecked(),
            alignment=str(self.align_combo.currentData() or "left"),
        )


class ManageStylePresetsDialog(QDialog):
    """Manage (add, edit, reorder, delete, reset) saved Style Presets."""

    def __init__(
        self,
        presets: list[StylePreset],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage Style Presets — မှတ်ထားသော စတိုင်များ")
        self.setMinimumSize(560, 400)
        self.presets: list[StylePreset] = [
            StylePreset(**p.to_dict()) for p in presets
        ]

        layout = QVBoxLayout(self)
        info = QLabel(
            "ပထမဆုံး Style ၉ ခုကို Ctrl+1 မှ Ctrl+9 shortcut ဖြင့်လည်း အမြန်သုံးနိုင်ပါတယ်။"
        )
        info.setStyleSheet("color: #374151;")
        layout.addWidget(info)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._edit_selected)
        layout.addWidget(self._list, 1)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("➕ Add")
        btn_add.clicked.connect(self._add_preset)
        btn_edit = QPushButton("✏️ Edit")
        btn_edit.clicked.connect(self._edit_selected)
        btn_up = QPushButton("▲ Up")
        btn_up.clicked.connect(lambda: self._move(-1))
        btn_down = QPushButton("▼ Down")
        btn_down.clicked.connect(lambda: self._move(1))
        btn_del = QPushButton("🗑️ Delete")
        btn_del.clicked.connect(self._delete_selected)
        btn_reset = QPushButton("Reset Defaults")
        btn_reset.clicked.connect(self._reset_defaults)

        for b in (btn_add, btn_edit, btn_up, btn_down, btn_del, btn_reset):
            btn_row.addWidget(b)
        layout.addLayout(btn_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._populate()

    def _populate(self, select_row: int = 0) -> None:
        self._list.clear()
        for idx, p in enumerate(self.presets):
            shortcut = f"Ctrl+{idx + 1}  " if idx < 9 else ""
            item = QListWidgetItem(f"{shortcut}{p.name}   —   {p.summary()}")
            self._list.addItem(item)
        if self.presets:
            self._list.setCurrentRow(max(0, min(select_row, len(self.presets) - 1)))

    def _add_preset(self) -> None:
        dlg = StylePresetEditDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.presets.append(dlg.build_preset())
            self._populate(len(self.presets) - 1)

    def _edit_selected(self) -> None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self.presets):
            return
        dlg = StylePresetEditDialog(
            self.presets[row],
            title="Edit Style Preset — စတိုင်ပြင်ရန်",
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.presets[row] = dlg.build_preset()
            self._populate(row)

    def _move(self, delta: int) -> None:
        row = self._list.currentRow()
        target = row + delta
        if row < 0 or target < 0 or target >= len(self.presets):
            return
        self.presets[row], self.presets[target] = self.presets[target], self.presets[row]
        self._populate(target)

    def _delete_selected(self) -> None:
        row = self._list.currentRow()
        if row < 0 or row >= len(self.presets):
            return
        del self.presets[row]
        self._populate(row)

    def _reset_defaults(self) -> None:
        self.presets = default_style_presets()
        self._populate(0)
