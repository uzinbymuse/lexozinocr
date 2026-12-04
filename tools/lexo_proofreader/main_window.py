"""Main side-by-side PDF + Word-style Proofreader window."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QFont,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextListFormat,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .chapters_dialog import ChapterHeaderDialog
from .docx_exporter import export_project_to_docx
from .find_replace import FindReplaceDialog
from .guide_dialog import InAppGuideDialog
from .header_cleaner import CleanHeadersDialog
from .lexo_installer import LexoInstallDialog
from .page_numbering_dialog import (
    POSITION_ITEMS,
    STYLE_ITEMS,
    PageNumberingDialog,
    position_label,
    style_label,
)
from .parser import page_text_to_html, parse_docx_file, parse_ocr_file
from .pdf_viewer import PdfViewerWidget
from .project import (
    PROJECT_EXTENSION,
    PageNumberingConfig,
    PageState,
    ProofreadProject,
    load_last_project_path,
    load_recent_projects,
)
from .projects_dialog import ProjectsManagerDialog
from .style_presets import (
    QT_ALIGN_FROM_KEY,
    ManageStylePresetsDialog,
    ParagraphFormatDialog,
    StylePreset,
    StylePresetEditDialog,
    load_style_presets,
    save_style_presets,
)

DEFAULT_FONT_FAMILY = "Pyidaungsu"
DEFAULT_FONT_SIZE = 12.0


class ImportProjectDialog(QDialog):
    """Dialog to import both PDF + OCR/Word, or swap/open just ONE file."""

    def __init__(
        self,
        *,
        has_open_project: bool = False,
        current_pdf_name: str = "",
        current_ocr_name: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import / Replace File (ဖိုင်သွင်းရန် / ပြောင်းထည့်ရန်)")
        self.setMinimumWidth(580)
        self._has_open_project = has_open_project

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        if has_open_project:
            intro_text = (
                "ဖိုင် ၂ ခုလုံး (Project အသစ်) သို့မဟုတ် ၁ ခုတည်း (PDF သီးသန့် / OCR-Word သီးသန့်) "
                "ရွေးပြီး ပြောင်းထည့်နိုင်ပါတယ်။\n"
                "အလွတ်ထားခဲ့တဲ့ဘက်ကို လက်ရှိဖွင့်ထားတဲ့အတိုင်း ဆက်ထိန်းထားပေးပါမယ်။"
            )
        else:
            intro_text = (
                "PDF ဖိုင်နှင့် OCR (.txt / .md) သို့မဟုတ် Word (.docx) ဖိုင် ၂ ခုလုံး "
                "(သို့မဟုတ် ၁ ခုတည်း) ရွေးပြီး ဖွင့်နိုင်ပါတယ်။"
            )
        intro = QLabel(intro_text)
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #374151;")
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(10)

        # PDF row
        pdf_row = QHBoxLayout()
        self.pdf_edit = QLineEdit()
        pdf_hint = (
            f"မပြောင်းလိုပါက အလွတ်ထားပါ (လက်ရှိ: {current_pdf_name})"
            if has_open_project and current_pdf_name
            else "PDF ဖိုင်ရွေးပါ (.pdf)..."
        )
        self.pdf_edit.setPlaceholderText(pdf_hint)
        btn_pdf = QPushButton("Browse PDF...")
        btn_pdf.clicked.connect(self._browse_pdf)
        pdf_row.addWidget(self.pdf_edit, 1)
        pdf_row.addWidget(btn_pdf)
        form.addRow("PDF ဖိုင်:", pdf_row)

        # OCR / Word row
        ocr_row = QHBoxLayout()
        self.ocr_edit = QLineEdit()
        ocr_hint = (
            f"မပြောင်းလိုပါက အလွတ်ထားပါ (လက်ရှိ: {current_ocr_name})"
            if has_open_project and current_ocr_name
            else "OCR / Word ဖိုင်ရွေးပါ (.txt, .md, .docx)..."
        )
        self.ocr_edit.setPlaceholderText(ocr_hint)
        btn_ocr = QPushButton("Browse Text / Word...")
        btn_ocr.clicked.connect(self._browse_ocr)
        ocr_row.addWidget(self.ocr_edit, 1)
        ocr_row.addWidget(btn_ocr)
        form.addRow("OCR / Word (.txt/.md/.docx):", ocr_row)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Import / Apply")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_pdf(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Select Lexo PDF", "", "PDF Files (*.pdf)"
        )
        if not path_str:
            return
        self.pdf_edit.setText(path_str)
        # Auto-detect matching .txt, .md, or .docx only when starting fresh (no open project)
        if not self._has_open_project and not self.ocr_edit.text().strip():
            pdf_path = Path(path_str)
            candidates = [
                pdf_path.with_suffix(".txt"),
                pdf_path.with_suffix(".md"),
                pdf_path.with_suffix(".markdown"),
                pdf_path.with_name(f"{pdf_path.stem}_proofread.docx"),
                pdf_path.with_suffix(".docx"),
            ]
            for candidate in candidates:
                if candidate.exists():
                    self.ocr_edit.setText(str(candidate))
                    break

    def _browse_ocr(self) -> None:
        start_dir = ""
        if self.pdf_edit.text().strip():
            start_dir = str(Path(self.pdf_edit.text().strip()).parent)
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Select OCR Text / Markdown / Word (.docx)",
            start_dir,
            "Supported Files (*.txt *.md *.markdown *.docx);;"
            "Word Document (*.docx);;OCR Text / Markdown (*.txt *.md *.markdown);;"
            "All Files (*.*)",
        )
        if path_str:
            self.ocr_edit.setText(path_str)

    def _validate_and_accept(self) -> None:
        raw_pdf = self.pdf_edit.text().strip()
        raw_ocr = self.ocr_edit.text().strip()
        if not raw_pdf and not raw_ocr:
            QMessageBox.warning(
                self,
                "ဖိုင်ရွေးပေးပါ",
                "PDF ဖိုင် သို့မဟုတ် OCR/Word ဖိုင် အနည်းဆုံး ၁ ခု ရွေးပေးပါ။",
            )
            return
        if raw_pdf and not Path(raw_pdf).is_file():
            QMessageBox.warning(self, "PDF မတွေ့ပါ", "PDF ဖိုင်ကို မှန်ကန်စွာ ရွေးပေးပါ။")
            return
        if raw_ocr and not Path(raw_ocr).is_file():
            QMessageBox.warning(
                self,
                "Text / Word ဖိုင် မတွေ့ပါ",
                "OCR (.txt / .md) သို့မဟုတ် Word (.docx) ဖိုင်ကို မှန်ကန်စွာ ရွေးပေးပါ။",
            )
            return
        self.accept()

    def selected_paths(self) -> tuple[Path | None, Path | None]:
        raw_pdf = self.pdf_edit.text().strip()
        raw_ocr = self.ocr_edit.text().strip()
        return (Path(raw_pdf) if raw_pdf else None), (Path(raw_ocr) if raw_ocr else None)


class ExportDocxDialog(QDialog):
    """Export options dialog for Word (.docx) output."""

    def __init__(
        self,
        default_output: Path,
        default_font: str = DEFAULT_FONT_FAMILY,
        default_size: float = DEFAULT_FONT_SIZE,
        numbering: PageNumberingConfig | None = None,
        hidden_count: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Word (.docx)")
        self.setMinimumWidth(540)
        self._base_numbering = numbering or PageNumberingConfig()

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        out_row = QHBoxLayout()
        self.path_edit = QLineEdit(str(default_output))
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse)
        out_row.addWidget(self.path_edit, 1)
        out_row.addWidget(btn_browse)
        form.addRow("Save as (.docx):", out_row)

        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(default_font))
        self.font_combo.setEditText(default_font)
        form.addRow("Default Font:", self.font_combo)

        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(8.0, 48.0)
        self.size_spin.setSingleStep(0.5)
        self.size_spin.setValue(default_size)
        self.size_spin.setSuffix(" pt")
        form.addRow("Default Size:", self.size_spin)

        self.page_breaks_cb = QCheckBox(
            "PDF စာမျက်နှာအတိုင်း Word မှာ Page Break ခြားပေးမယ်"
        )
        self.page_breaks_cb.setChecked(True)
        form.addRow("", self.page_breaks_cb)

        self.num_enabled_cb = QCheckBox(
            f"စာမျက်နှာနံပါတ် ထည့်မယ် (PDF Page {self._base_numbering.start_pdf_page}"
            f" → {self._base_numbering.start_number} · ဖျောက်ထား: {hidden_count} မျက်နှာ)"
        )
        self.num_enabled_cb.setChecked(self._base_numbering.enabled)
        self.num_enabled_cb.toggled.connect(self._sync_num_controls)
        form.addRow("Page Numbers:", self.num_enabled_cb)

        self.num_style_combo = QComboBox()
        for key, label in STYLE_ITEMS:
            self.num_style_combo.addItem(label, key)
        sidx = self.num_style_combo.findData(self._base_numbering.style)
        if sidx >= 0:
            self.num_style_combo.setCurrentIndex(sidx)
        form.addRow("ဂဏန်းပုံစံ:", self.num_style_combo)

        self.num_pos_combo = QComboBox()
        for key, label in POSITION_ITEMS:
            self.num_pos_combo.addItem(label, key)
        pidx = self.num_pos_combo.findData(self._base_numbering.position)
        if pidx >= 0:
            self.num_pos_combo.setCurrentIndex(pidx)
        form.addRow("နံပါတ်နေရာ:", self.num_pos_combo)

        layout.addLayout(form)
        self._sync_num_controls(self.num_enabled_cb.isChecked())

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Export Word (.docx)")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _sync_num_controls(self, enabled: bool) -> None:
        self.num_style_combo.setEnabled(enabled)
        self.num_pos_combo.setEnabled(enabled)

    def _browse(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Save Word Document", self.path_edit.text(), "Word Document (*.docx)"
        )
        if path_str:
            if not path_str.lower().endswith(".docx"):
                path_str += ".docx"
            self.path_edit.setText(path_str)

    def options(self) -> tuple[Path, str, float, bool, PageNumberingConfig]:
        out = Path(self.path_edit.text().strip())
        if out.suffix.lower() != ".docx":
            out = out.with_suffix(".docx")
        font_name = self.font_combo.currentText().strip() or DEFAULT_FONT_FAMILY
        cfg = PageNumberingConfig(
            enabled=self.num_enabled_cb.isChecked(),
            start_pdf_page=self._base_numbering.start_pdf_page,
            start_number=self._base_numbering.start_number,
            style=str(self.num_style_combo.currentData() or "myanmar"),
            position=str(self.num_pos_combo.currentData() or "header_center"),
        )
        return (
            out,
            font_name,
            float(self.size_spin.value()),
            self.page_breaks_cb.isChecked(),
            cfg,
        )


class _DocxExportWorker(QThread):
    """Run Word (.docx) export off the UI thread so the window stays responsive."""

    progress = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        project: ProofreadProject,
        output_path: Path,
        *,
        default_font: str,
        default_size_pt: float,
        page_breaks: bool,
        numbering: PageNumberingConfig,
    ) -> None:
        super().__init__()
        self._project = project
        self._output_path = output_path
        self._default_font = default_font
        self._default_size_pt = default_size_pt
        self._page_breaks = page_breaks
        self._numbering = numbering

    def run(self) -> None:
        try:
            export_project_to_docx(
                self._project,
                self._output_path,
                default_font=self._default_font,
                default_size_pt=self._default_size_pt,
                page_breaks=self._page_breaks,
                numbering=self._numbering,
                progress_callback=lambda done, total: self.progress.emit(done, total),
            )
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(str(self._output_path))


class ProofreaderMainWindow(QMainWindow):
    """Side-by-side PDF viewer and Word-like rich text editor."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Lexo Proofreader — Side-by-Side PDF & Word Editor")
        self.resize(1420, 880)

        self.project: ProofreadProject | None = None
        self._loading_page = False
        self._dirty = False
        self._find_dialog: FindReplaceDialog | None = None
        self._style_presets: list[StylePreset] = load_style_presets()

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(2000)
        self._autosave_timer.timeout.connect(self._perform_autosave)

        self._build_ui()
        self._build_shortcuts()
        self._apply_app_style()
        self._update_controls_enabled()

        # Auto-resume last session after the window finishes showing
        QTimer.singleShot(150, self._try_resume_last_session)

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        # 0. Menu Bar (File -> New, Open, Recent Projects, Save, Save As, Export, Close)
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("File")

        self._act_new = QAction("📂 Import PDF + OCR...", self)
        self._act_new.setShortcut(QKeySequence("Ctrl+N"))
        self._act_new.triggered.connect(self.import_new_project)
        file_menu.addAction(self._act_new)

        self._act_projects = QAction("📚 Projects / Recent...", self)
        self._act_projects.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self._act_projects.triggered.connect(self.open_projects_manager)
        file_menu.addAction(self._act_projects)

        self._act_open = QAction("📄 Open Project File...", self)
        self._act_open.setShortcut(QKeySequence("Ctrl+O"))
        self._act_open.triggered.connect(self.open_project_dialog)
        file_menu.addAction(self._act_open)

        self._recent_menu = QMenu("Recent Projects", self)
        self._recent_menu.aboutToShow.connect(self._rebuild_recent_menu)
        file_menu.addMenu(self._recent_menu)

        file_menu.addSeparator()

        self._act_save = QAction("💾 Save Project", self)
        self._act_save.setShortcut(QKeySequence("Ctrl+S"))
        self._act_save.triggered.connect(self.save_now)
        file_menu.addAction(self._act_save)

        self._act_save_as = QAction("💾 Save Project As...", self)
        self._act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self._act_save_as.triggered.connect(self.save_project_as)
        file_menu.addAction(self._act_save_as)

        file_menu.addSeparator()

        self._act_export = QAction("📝 Export Word (.docx)...", self)
        self._act_export.setShortcut(QKeySequence("Ctrl+E"))
        self._act_export.triggered.connect(self.export_word_dialog)
        file_menu.addAction(self._act_export)

        self._act_close_project = QAction("Close Project", self)
        self._act_close_project.triggered.connect(self.close_project)
        file_menu.addAction(self._act_close_project)

        file_menu.addSeparator()

        self._act_launch_lexo = QAction("🚀 Open Lexo GUI (OCR App)", self)
        self._act_launch_lexo.triggered.connect(self.launch_lexo_gui)
        file_menu.addAction(self._act_launch_lexo)

        file_menu.addSeparator()

        act_exit = QAction("Exit", self)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        # Page Menu (Insert missing page, Attach photo, Skip duplicate, Page numbering)
        page_menu = menu_bar.addMenu("Page")

        self._act_insert_after = QAction("➕ Insert Missing Page After", self)
        self._act_insert_after.triggered.connect(self.insert_page_after)
        page_menu.addAction(self._act_insert_after)

        self._act_insert_before = QAction("➕ Insert Missing Page Before", self)
        self._act_insert_before.triggered.connect(self.insert_page_before)
        page_menu.addAction(self._act_insert_before)

        page_menu.addSeparator()

        self._act_attach_img = QAction("🖼️ Attach Photo (.jpg/.png)...", self)
        self._act_attach_img.triggered.connect(self.attach_image_to_current_page)
        page_menu.addAction(self._act_attach_img)

        self._act_remove_img = QAction("Remove Attached Photo", self)
        self._act_remove_img.triggered.connect(self.remove_attached_image)
        page_menu.addAction(self._act_remove_img)

        page_menu.addSeparator()

        self._act_skip_page = QAction("🗑️ Skip / Restore Duplicate Page", self)
        self._act_skip_page.triggered.connect(self._menu_toggle_skip)
        page_menu.addAction(self._act_skip_page)

        self._act_delete_page = QAction("❌ Delete Page (စာမျက်နှာဖျက်ရန်)", self)
        self._act_delete_page.triggered.connect(self.delete_current_page)
        page_menu.addAction(self._act_delete_page)

        page_menu.addSeparator()

        self._act_shift_text_up = QAction(
            "⬆️ Delete Text & Pull Next (စာသားဖျက်ပြီး နောက်စာမျက်နှာ အစားထိုး)", self
        )
        self._act_shift_text_up.triggered.connect(self.shift_text_up_from_current)
        page_menu.addAction(self._act_shift_text_up)

        self._act_shift_text_down = QAction(
            "⬇️ Push Text Down (စာသားအလွတ်ထည့်ပြီး နောက်သို့ရွှေ့)", self
        )
        self._act_shift_text_down.triggered.connect(self.shift_text_down_from_current)
        page_menu.addAction(self._act_shift_text_down)

        page_menu.addSeparator()

        self._act_page_numbers = QAction("# Page Numbers...", self)
        self._act_page_numbers.triggered.connect(self.open_page_numbering_dialog)
        page_menu.addAction(self._act_page_numbers)

        self._act_clean_headers = QAction("🧹 Clean Headers / Footers...", self)
        self._act_clean_headers.triggered.connect(self.open_clean_headers_dialog)
        page_menu.addAction(self._act_clean_headers)

        self._act_chapter_header = QAction("📖 Chapter Headers (အခန်းခေါင်းစီး)...", self)
        self._act_chapter_header.triggered.connect(self.open_chapter_header_dialog)
        page_menu.addAction(self._act_chapter_header)

        # Help Menu (In-App Guide)
        help_menu = menu_bar.addMenu("Help")
        self._act_guide = QAction("📖 အသုံးပြုနည်း လမ်းညွှန် (In-App Guide)", self)
        self._act_guide.setShortcut(QKeySequence("F1"))
        self._act_guide.triggered.connect(self.open_in_app_guide)
        help_menu.addAction(self._act_guide)

        # 1. Top primary toolbar (compact so all buttons stay visible without "..." overflow)
        top_bar = QToolBar("Main", self)
        top_bar.setMovable(False)
        top_bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, top_bar)

        btn_import = QPushButton("📂 Import")
        btn_import.setToolTip("PDF + OCR ဖိုင်နှစ်ခု Import လုပ်ရန် (Ctrl+N)")
        btn_import.clicked.connect(self.import_new_project)
        top_bar.addWidget(btn_import)

        btn_projects = QPushButton("📚 Projects")
        btn_projects.setToolTip("လုပ်လက်စ Project များ ဖွင့်ရန် (Ctrl+Shift+O)")
        btn_projects.clicked.connect(self.open_projects_manager)
        top_bar.addWidget(btn_projects)

        self._btn_save_tb = QPushButton("💾 Save")
        self._btn_save_tb.setToolTip("Project သိမ်းရန် (Ctrl+S · Save As ကို File Menu မှ သုံးနိုင်သည်)")
        self._btn_save_tb.clicked.connect(self.save_now)
        top_bar.addWidget(self._btn_save_tb)

        top_bar.addSeparator()

        self._btn_toggle_pages = QPushButton("☰")
        self._btn_toggle_pages.setToolTip("Pages Sidebar ဖွင့်/ပိတ်")
        self._btn_toggle_pages.setFixedWidth(30)
        self._btn_toggle_pages.setCheckable(True)
        self._btn_toggle_pages.setChecked(True)
        self._btn_toggle_pages.clicked.connect(self._toggle_page_list)
        top_bar.addWidget(self._btn_toggle_pages)

        self._btn_first = QPushButton("⏮")
        self._btn_first.setToolTip("First Page")
        self._btn_first.setFixedWidth(28)
        self._btn_first.clicked.connect(lambda: self.go_to_page(0))
        top_bar.addWidget(self._btn_first)

        self._btn_prev = QPushButton("◀")
        self._btn_prev.setToolTip("Previous Page (Alt+Left)")
        self._btn_prev.setFixedWidth(28)
        self._btn_prev.clicked.connect(self.prev_page)
        top_bar.addWidget(self._btn_prev)

        self._page_spin = QSpinBox()
        self._page_spin.setMinimum(1)
        self._page_spin.setMaximum(1)
        self._page_spin.setFixedWidth(68)
        self._page_spin.valueChanged.connect(self._on_spin_changed)
        top_bar.addWidget(self._page_spin)

        self._lbl_page_total = QLabel("/ 0")
        self._lbl_page_total.setStyleSheet("padding: 0 4px; font-weight: 600; color: #374151;")
        top_bar.addWidget(self._lbl_page_total)

        self._btn_next = QPushButton("▶")
        self._btn_next.setToolTip("Next Page (Alt+Right)")
        self._btn_next.setFixedWidth(28)
        self._btn_next.clicked.connect(self.next_page)
        top_bar.addWidget(self._btn_next)

        self._btn_last = QPushButton("⏭")
        self._btn_last.setToolTip("Last Page")
        self._btn_last.setFixedWidth(28)
        self._btn_last.clicked.connect(self._go_last_page)
        top_bar.addWidget(self._btn_last)

        top_bar.addSeparator()

        self._btn_done = QPushButton("✓ Done")
        self._btn_done.setCheckable(True)
        self._btn_done.setToolTip("ဒီစာမျက်နှာ ပြင်ပြီးကြောင်း မှတ်ထားရန် (Ctrl+D)")
        self._btn_done.clicked.connect(self._toggle_current_page_done)
        top_bar.addWidget(self._btn_done)

        self._btn_page_numbers = QPushButton("# Num")
        self._btn_page_numbers.setToolTip(
            "ပုံနှိပ်စာမျက်နှာနံပါတ် စတင်မည့် PDF စာမျက်နှာနှင့် ပုံစံသတ်မှတ်ရန်"
        )
        self._btn_page_numbers.clicked.connect(self.open_page_numbering_dialog)
        top_bar.addWidget(self._btn_page_numbers)

        self._btn_hide_num = QPushButton("🚫 Hide #")
        self._btn_hide_num.setCheckable(True)
        self._btn_hide_num.setToolTip(
            "အခန်းအစ စာမျက်နှာမှာ နံပါတ်အလွတ်ထားရန် (နံပါတ်အစဉ်မပျက် နောက်စာမျက်နှာဆက်တပ်မယ်)"
        )
        self._btn_hide_num.clicked.connect(self._toggle_current_page_hide_number)
        top_bar.addWidget(self._btn_hide_num)

        self._btn_insert_menu = QPushButton("➕ Page ▾")
        self._btn_insert_menu.setToolTip(
            "စာမျက်နှာထပ်ထည့် / ပုံတွဲ / အခန်းခေါင်းစီး / Header ရှင်း / ဖျက်ရန်"
        )
        insert_menu = QMenu(self._btn_insert_menu)
        insert_menu.addAction(self._act_insert_after)
        insert_menu.addAction(self._act_insert_before)
        insert_menu.addSeparator()
        insert_menu.addAction(self._act_attach_img)
        insert_menu.addAction(self._act_remove_img)
        insert_menu.addSeparator()
        insert_menu.addAction(self._act_chapter_header)
        insert_menu.addAction(self._act_clean_headers)
        insert_menu.addSeparator()
        insert_menu.addAction(self._act_shift_text_up)
        insert_menu.addAction(self._act_shift_text_down)
        insert_menu.addSeparator()
        insert_menu.addAction(self._act_delete_page)
        self._btn_insert_menu.setMenu(insert_menu)
        top_bar.addWidget(self._btn_insert_menu)

        self._btn_skip = QPushButton("🗑️ Skip")
        self._btn_skip.setObjectName("skipButton")
        self._btn_skip.setCheckable(True)
        self._btn_skip.setToolTip(
            "ထပ်နေသော PDF စာမျက်နှာကို ဖယ်ထားရန် (Word ထဲမထည့်ပါ၊ စာမျက်နှာနံပါတ် မရေတွက်ပါ)"
        )
        self._btn_skip.clicked.connect(self._toggle_current_page_excluded)
        top_bar.addWidget(self._btn_skip)

        self._lbl_progress = QLabel(" 0 / 0 ")
        self._lbl_progress.setStyleSheet("padding: 0 5px; color: #059669; font-weight: 600;")
        top_bar.addWidget(self._lbl_progress)

        spacer = QWidget()
        spacer.setMinimumWidth(4)
        from PySide6.QtWidgets import QSizePolicy

        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top_bar.addWidget(spacer)

        self._btn_lexo_gui = QPushButton("🚀 Lexo")
        self._btn_lexo_gui.setToolTip("Lexo OCR Desktop App (lexo gui) ကို ဖွင့်ရန်")
        self._btn_lexo_gui.clicked.connect(self.launch_lexo_gui)
        top_bar.addWidget(self._btn_lexo_gui)

        self._btn_guide = QPushButton("❓ Guide")
        self._btn_guide.setToolTip("အသုံးပြုနည်း လမ်းညွှန် ဖတ်ရန် (F1)")
        self._btn_guide.clicked.connect(self.open_in_app_guide)
        top_bar.addWidget(self._btn_guide)

        self._btn_export = QPushButton("📝 Export Word")
        self._btn_export.setObjectName("exportButton")
        self._btn_export.setToolTip("Word (.docx) ဖိုင် ထုတ်ရန် (Ctrl+E)")
        self._btn_export.clicked.connect(self.export_word_dialog)
        top_bar.addWidget(self._btn_export)

        # 2. Central Splitter: [Page Navigator] | [PDF Viewer] | [Word-like Editor]
        self._main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.setCentralWidget(self._main_splitter)

        # Left sidebar: Page Navigator
        self._page_list = QListWidget(self)
        self._page_list.setMinimumWidth(135)
        self._page_list.setMaximumWidth(220)
        self._page_list.currentRowChanged.connect(self._on_page_list_selected)
        self._page_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._page_list.customContextMenuRequested.connect(self._on_page_list_context_menu)
        self._main_splitter.addWidget(self._page_list)

        # Center-left: PDF Viewer
        self.pdf_viewer = PdfViewerWidget(self)
        self._main_splitter.addWidget(self.pdf_viewer)

        # Right pane: Word-like toolbar + QTextEdit
        editor_container = QWidget(self)
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)

        editor_layout.addWidget(self._build_word_toolbar())

        # Smart banner shown whenever the user clears an entire page's text
        self._empty_page_banner = QWidget(self)
        self._empty_page_banner.setStyleSheet(
            "QWidget { background-color: #fef3c7; border-bottom: 1px solid #f59e0b; }"
            "QLabel { color: #92400e; font-size: 12px; font-weight: 500; border: none; }"
            "QPushButton { background-color: #d97706; color: #ffffff; border: none;"
            " border-radius: 4px; padding: 4px 10px; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { background-color: #b45309; }"
        )
        banner_row = QHBoxLayout(self._empty_page_banner)
        banner_row.setContentsMargins(10, 5, 10, 5)
        banner_row.addWidget(
            QLabel(
                "ဒီစာမျက်နှာ စာသားအလွတ်ဖြစ်နေပါတယ် — နောက်စာမျက်နှာစာသားတွေကို အပေါ်သို့ အစားထိုးရွှေ့မလား?"
            )
        )
        banner_row.addStretch()
        btn_pull = QPushButton("⬆️ နောက်စာမျက်နှာ အစားထိုးမယ်")
        btn_pull.clicked.connect(self.shift_text_up_from_current)
        banner_row.addWidget(btn_pull)
        self._empty_page_banner.hide()
        editor_layout.addWidget(self._empty_page_banner)

        self.editor = QTextEdit(self)
        self.editor.setAcceptRichText(True)
        self.editor.setTabStopDistance(36)
        default_qfont = QFont(DEFAULT_FONT_FAMILY, int(DEFAULT_FONT_SIZE))
        self.editor.setFont(default_qfont)
        self.editor.textChanged.connect(self._on_editor_text_changed)
        self.editor.cursorPositionChanged.connect(self._sync_toolbar_to_cursor)
        editor_layout.addWidget(self.editor, 1)

        self._main_splitter.addWidget(editor_container)
        self._main_splitter.setStretchFactor(0, 0)
        self._main_splitter.setStretchFactor(1, 5)
        self._main_splitter.setStretchFactor(2, 5)
        self._main_splitter.setSizes([140, 620, 660])

        # 3. Status bar
        status = QStatusBar(self)
        self.setStatusBar(status)
        self._lbl_autosave = QLabel("Ready")
        self._lbl_autosave.setStyleSheet("color: #4b5563; padding-right: 8px;")
        status.addPermanentWidget(self._lbl_autosave)

    def _build_word_toolbar(self) -> QWidget:
        wrapper = QWidget(self)
        wrapper.setObjectName("wordToolbar")
        v = QVBoxLayout(wrapper)
        v.setContentsMargins(6, 5, 6, 5)
        v.setSpacing(4)

        # Row 1: Style, Font, Size, B/I/U
        row1 = QHBoxLayout()
        row1.setSpacing(5)

        self._style_combo = QComboBox()
        self._style_combo.addItems(["Normal", "Heading 1", "Heading 2", "Heading 3"])
        self._style_combo.setFixedWidth(105)
        self._style_combo.activated.connect(self._apply_heading_style)
        row1.addWidget(self._style_combo)

        self._font_combo = QFontComboBox()
        self._font_combo.setFixedWidth(165)
        self._font_combo.setCurrentFont(QFont(DEFAULT_FONT_FAMILY))
        self._font_combo.setEditText(DEFAULT_FONT_FAMILY)
        self._font_combo.textActivated.connect(self._apply_font_family)
        row1.addWidget(self._font_combo)

        self._size_combo = QComboBox()
        self._size_combo.setEditable(True)
        self._size_combo.addItems(
            ["9", "10", "11", "12", "13", "14", "16", "18", "20", "24", "28", "36"]
        )
        self._size_combo.setCurrentText("12")
        self._size_combo.setFixedWidth(58)
        self._size_combo.textActivated.connect(self._apply_font_size)
        row1.addWidget(self._size_combo)

        self._btn_bold = QPushButton("B")
        self._btn_bold.setCheckable(True)
        self._btn_bold.setFixedWidth(30)
        self._btn_bold.setStyleSheet("font-weight: bold;")
        self._btn_bold.setToolTip("Bold (Ctrl+B)")
        self._btn_bold.clicked.connect(self._toggle_bold)
        row1.addWidget(self._btn_bold)

        self._btn_italic = QPushButton("I")
        self._btn_italic.setCheckable(True)
        self._btn_italic.setFixedWidth(30)
        self._btn_italic.setStyleSheet("font-style: italic; font-family: serif;")
        self._btn_italic.setToolTip("Italic (Ctrl+I)")
        self._btn_italic.clicked.connect(self._toggle_italic)
        row1.addWidget(self._btn_italic)

        self._btn_underline = QPushButton("U")
        self._btn_underline.setCheckable(True)
        self._btn_underline.setFixedWidth(30)
        self._btn_underline.setStyleSheet("text-decoration: underline;")
        self._btn_underline.setToolTip("Underline (Ctrl+U)")
        self._btn_underline.clicked.connect(self._toggle_underline)
        row1.addWidget(self._btn_underline)

        row1.addStretch()

        self._btn_find = QPushButton("🔍 Find & Replace")
        self._btn_find.setToolTip("Find & Replace (Ctrl+H)")
        self._btn_find.clicked.connect(self.open_find_replace)
        row1.addWidget(self._btn_find)

        v.addLayout(row1)

        # Row 2: Alignment, Lists, Undo/Redo, Reset Pyidaungsu 12
        row2 = QHBoxLayout()
        row2.setSpacing(5)

        self._btn_align_left = QPushButton("Left")
        self._btn_align_left.setCheckable(True)
        self._btn_align_left.clicked.connect(
            lambda: self._set_alignment(Qt.AlignmentFlag.AlignLeft)
        )

        self._btn_align_center = QPushButton("Center")
        self._btn_align_center.setCheckable(True)
        self._btn_align_center.clicked.connect(
            lambda: self._set_alignment(Qt.AlignmentFlag.AlignHCenter)
        )

        self._btn_align_right = QPushButton("Right")
        self._btn_align_right.setCheckable(True)
        self._btn_align_right.clicked.connect(
            lambda: self._set_alignment(Qt.AlignmentFlag.AlignRight)
        )

        self._btn_align_justify = QPushButton("Justify")
        self._btn_align_justify.setCheckable(True)
        self._btn_align_justify.clicked.connect(
            lambda: self._set_alignment(Qt.AlignmentFlag.AlignJustify)
        )

        for btn in (
            self._btn_align_left,
            self._btn_align_center,
            self._btn_align_right,
            self._btn_align_justify,
        ):
            row2.addWidget(btn)

        btn_bullet = QPushButton("• List")
        btn_bullet.setToolTip("Bulleted List")
        btn_bullet.clicked.connect(
            lambda: self._toggle_list(QTextListFormat.Style.ListDisc)
        )
        row2.addWidget(btn_bullet)

        btn_number = QPushButton("1. List")
        btn_number.setToolTip("Numbered List")
        btn_number.clicked.connect(
            lambda: self._toggle_list(QTextListFormat.Style.ListDecimal)
        )
        row2.addWidget(btn_number)

        self._btn_first_indent = QPushButton("⇥ 1st Tab")
        self._btn_first_indent.setCheckable(True)
        self._btn_first_indent.setToolTip(
            "စာပိုဒ်အစ ပထမစာကြောင်း 1-Tab (0.5 in / 36pt) အတွင်းဝင် အဖွင့်/အပိတ်"
        )
        self._btn_first_indent.clicked.connect(self._toggle_first_line_indent)
        row2.addWidget(self._btn_first_indent)

        btn_indent_dec = QPushButton("⇤")
        btn_indent_dec.setFixedWidth(28)
        btn_indent_dec.setToolTip("ဘယ်ဘောင်သွင်း လျှော့ရန် (Decrease Indent)")
        btn_indent_dec.clicked.connect(lambda: self._adjust_left_indent(-18.0))
        row2.addWidget(btn_indent_dec)

        btn_indent_inc = QPushButton("⇥")
        btn_indent_inc.setFixedWidth(28)
        btn_indent_inc.setToolTip("ဘယ်ဘောင်သွင်း တိုးရန် (Increase Indent — ဂါထာ/ကိုးကား)")
        btn_indent_inc.clicked.connect(lambda: self._adjust_left_indent(18.0))
        row2.addWidget(btn_indent_inc)

        btn_paragraph = QPushButton("¶ Paragraph")
        btn_paragraph.setToolTip(
            "စာပိုဒ်အသေးစိတ်ညှိရန် (First-Line Indent, Left/Right Indent, Line Spacing, Space Before/After)"
        )
        btn_paragraph.clicked.connect(self.open_paragraph_dialog)
        row2.addWidget(btn_paragraph)

        btn_undo = QPushButton("↶")
        btn_undo.setFixedWidth(28)
        btn_undo.setToolTip("Undo (Ctrl+Z)")
        btn_undo.clicked.connect(lambda: self.editor.undo())
        row2.addWidget(btn_undo)

        btn_redo = QPushButton("↷")
        btn_redo.setFixedWidth(28)
        btn_redo.setToolTip("Redo (Ctrl+Y)")
        btn_redo.clicked.connect(lambda: self.editor.redo())
        row2.addWidget(btn_redo)

        row2.addStretch()

        btn_reset_font = QPushButton("Pyidaungsu 12")
        btn_reset_font.setToolTip(
            "ရွေးထားတဲ့စာသား (သို့) ဒီစာမျက်နှာတစ်ခုလုံးကို Pyidaungsu 12pt ပြန်ညှိရန်"
        )
        btn_reset_font.clicked.connect(self._reset_to_pyidaungsu_12)
        row2.addWidget(btn_reset_font)

        v.addLayout(row2)

        # Row 3: Quick Saved Style / Header Presets bar
        self._styles_row_layout = QHBoxLayout()
        self._styles_row_layout.setSpacing(4)
        self._rebuild_quick_styles_bar()
        v.addLayout(self._styles_row_layout)
        return wrapper

    def _rebuild_quick_styles_bar(self) -> None:
        while self._styles_row_layout.count():
            item = self._styles_row_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        lbl = QLabel("⭐ Styles:")
        lbl.setStyleSheet("color: #475569; font-weight: 600; font-size: 11px;")
        self._styles_row_layout.addWidget(lbl)

        for idx, preset in enumerate(self._style_presets):
            btn = QPushButton(preset.name)
            sc_hint = f" (Ctrl+{idx + 1})" if idx < 9 else ""
            btn.setToolTip(f"{preset.summary()}{sc_hint}")
            btn.setStyleSheet(
                "QPushButton { padding: 3px 8px; border: 1px solid #cbd5e1;"
                " border-radius: 10px; background: #eff6ff; color: #1e40af;"
                " font-size: 11px; font-weight: 500; }"
                "QPushButton:hover { background: #dbeafe; border-color: #3b82f6; }"
            )
            btn.clicked.connect(lambda _c=False, p=preset: self.apply_style_preset(p))
            self._styles_row_layout.addWidget(btn)

        self._styles_row_layout.addStretch()

        btn_save_style = QPushButton("+ Save Style")
        btn_save_style.setToolTip(
            "လက်ရှိ Cursor/Select လုပ်ထားတဲ့ စာသားပုံစံကို Style အသစ်အနေနဲ့ မှတ်ထားရန်"
        )
        btn_save_style.clicked.connect(self.save_current_format_as_style)
        self._styles_row_layout.addWidget(btn_save_style)

        btn_manage_styles = QPushButton("⚙ Manage")
        btn_manage_styles.setToolTip("မှတ်ထားသော Style များကို ပြင်ရန်/ဖျက်ရန်")
        btn_manage_styles.clicked.connect(self.open_manage_styles_dialog)
        self._styles_row_layout.addWidget(btn_manage_styles)

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.prev_page)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.next_page)
        QShortcut(QKeySequence("Ctrl+PgUp"), self, activated=self.prev_page)
        QShortcut(QKeySequence("Ctrl+PgDown"), self, activated=self.next_page)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._toggle_bold)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self._toggle_italic)
        QShortcut(QKeySequence("Ctrl+U"), self, activated=self._toggle_underline)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.open_find_replace)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.open_find_replace)
        QShortcut(QKeySequence("Ctrl+D"), self, activated=self._shortcut_toggle_done)
        QShortcut(QKeySequence("Ctrl+="), self, activated=self.pdf_viewer.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, activated=self.pdf_viewer.zoom_out)
        for num in range(1, 10):
            QShortcut(
                QKeySequence(f"Ctrl+{num}"),
                self,
                activated=lambda n=num - 1: self._apply_style_by_index(n),
            )

    def _apply_app_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background-color: #f3f4f6; }
            QToolBar {
                background-color: #ffffff;
                border-bottom: 1px solid #d1d5db;
                spacing: 4px;
                padding: 4px 6px;
            }
            QToolBar QPushButton {
                padding: 4px 7px;
                border: 1px solid #d1d5db;
                border-radius: 5px;
                background-color: #ffffff;
                color: #1f2937;
                font-size: 12px;
            }
            QToolBar QPushButton:hover { background-color: #f3f4f6; }
            QToolBar QPushButton:checked {
                background-color: #d1fae5;
                border-color: #10b981;
                color: #065f46;
                font-weight: 600;
            }
            QPushButton#skipButton:checked {
                background-color: #fee2e2;
                border-color: #ef4444;
                color: #991b1b;
                font-weight: 600;
            }
            QPushButton#exportButton {
                background-color: #2563eb;
                color: #ffffff;
                border: 1px solid #1d4ed8;
                font-weight: 600;
                padding: 6px 14px;
            }
            QPushButton#exportButton:hover { background-color: #1d4ed8; }
            QPushButton#exportButton:disabled {
                background-color: #93c5fd;
                border-color: #93c5fd;
            }
            QWidget#wordToolbar {
                background-color: #f8fafc;
                border-bottom: 1px solid #d1d5db;
            }
            QWidget#wordToolbar QPushButton {
                padding: 4px 8px;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                background: #ffffff;
                color: #1e293b;
                font-size: 12px;
            }
            QWidget#wordToolbar QPushButton:hover { background: #e2e8f0; }
            QWidget#wordToolbar QPushButton:checked {
                background: #dbeafe;
                border-color: #3b82f6;
                color: #1d4ed8;
            }
            QTextEdit {
                background-color: #ffffff;
                color: #111827;
                border: none;
                padding: 20px 26px;
                selection-background-color: #bfdbfe;
                selection-color: #111827;
            }
            QListWidget {
                background-color: #f9fafb;
                border: none;
                border-right: 1px solid #d1d5db;
                font-size: 12px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 6px 8px;
                border-radius: 4px;
            }
            QListWidget::item:selected {
                background-color: #dbeafe;
                color: #1e40af;
                font-weight: 600;
            }
            """
        )

    # ------------------------------------------------------------------ Project lifecycle

    def _try_resume_last_session(self) -> None:
        last_path = load_last_project_path()
        if last_path is None:
            return
        try:
            project = ProofreadProject.load(last_path)
            if not Path(project.pdf_path).is_file():
                return
            self._load_project(project)
            self.statusBar().showMessage(
                f"နောက်ဆုံးပြင်လက်စ Project ကို ပြန်ဖွင့်ပေးထားပါတယ်: {last_path.name}",
                5000,
            )
        except Exception:
            pass

    def _parse_text_or_docx(self, ocr_path: Path) -> tuple[dict[int, str], bool, bool]:
        """Parse .txt, .md, or .docx into (1-based page->html, has_markers, is_docx)."""
        is_docx = ocr_path.suffix.lower() == ".docx"
        if is_docx:
            parsed_docx = parse_docx_file(
                ocr_path,
                font_family=DEFAULT_FONT_FAMILY,
                font_size_pt=DEFAULT_FONT_SIZE,
            )
            return parsed_docx.pages_html, parsed_docx.has_page_breaks, True
        parsed = parse_ocr_file(ocr_path)
        pages_html = {
            num: page_text_to_html(
                txt,
                is_markdown=parsed.is_markdown,
                font_family=DEFAULT_FONT_FAMILY,
                font_size_pt=DEFAULT_FONT_SIZE,
            )
            for num, txt in parsed.pages.items()
        }
        return pages_html, parsed.has_markers, False

    def import_new_project(self) -> None:
        self._flush_current_page_and_save()
        cur_pdf_name = (
            Path(self.project.pdf_path).name
            if self.project is not None and self.project.pdf_path
            else ""
        )
        cur_ocr_name = (
            Path(self.project.ocr_path).name
            if self.project is not None and self.project.ocr_path
            else ""
        )
        dialog = ImportProjectDialog(
            has_open_project=self.project is not None,
            current_pdf_name=cur_pdf_name,
            current_ocr_name=cur_ocr_name,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        pdf_path, ocr_path = dialog.selected_paths()

        # Case 1: Project is ALREADY open and user picked ONLY ONE file -> swap just that side!
        if self.project is not None and (pdf_path is None) != (ocr_path is None):
            if ocr_path is not None:
                self._replace_project_ocr(ocr_path)
            elif pdf_path is not None:
                self._replace_project_pdf(pdf_path)
            return

        # Case 2: Starting a new project (both files, OR standalone PDF, OR standalone Word/Text)
        anchor_path = pdf_path or ocr_path
        assert anchor_path is not None
        existing_proj = anchor_path.with_name(f"{anchor_path.stem}{PROJECT_EXTENSION}")
        if existing_proj.exists():
            ans = QMessageBox.question(
                self,
                "ပြင်လက်စ Project တွေ့ပါတယ်",
                f"{existing_proj.name} ရှိပြီးသားဖြစ်နေပါတယ်။\n\n"
                "Yes = ပြင်လက်စ Project ကို ဆက်ဖွင့်မယ်\n"
                "No = ဖိုင်အသစ်ကနေ အစကပြန်စမယ်",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
            )
            if ans == QMessageBox.StandardButton.Cancel:
                return
            if ans == QMessageBox.StandardButton.Yes:
                self._open_project_file(existing_proj)
                return

        blank_html = page_text_to_html(
            "",
            font_family=DEFAULT_FONT_FAMILY,
            font_size_pt=DEFAULT_FONT_SIZE,
        )
        try:
            pdf_pages = self.pdf_viewer.open_pdf(pdf_path) if pdf_path is not None else 0
            if ocr_path is not None:
                pages_html, has_markers, is_docx = self._parse_text_or_docx(ocr_path)
            else:
                pages_html, has_markers, is_docx = {}, True, False
        except Exception as exc:
            QMessageBox.critical(self, "Import Error", f"ဖိုင်ဖွင့်မရပါ:\n{exc}")
            return

        imported_count = len(pages_html)
        total_pages = max(pdf_pages, max(pages_html.keys(), default=0), 1)
        pages = {
            page_num: PageState(
                html=pages_html.get(page_num, blank_html),
                done=False,
                pdf_page=page_num if (pdf_path is not None and page_num <= pdf_pages) else None,
            )
            for page_num in range(1, total_pages + 1)
        }

        project = ProofreadProject(
            pdf_path=str(pdf_path.resolve()) if pdf_path is not None else "",
            ocr_path=str(ocr_path.resolve()) if ocr_path is not None else "",
            page_count=total_pages,
            current_page=0,
            default_font=DEFAULT_FONT_FAMILY,
            default_font_size=DEFAULT_FONT_SIZE,
            pages=pages,
            project_path=existing_proj,
        )
        project.save()
        self._load_project(project)

        if ocr_path is not None and not has_markers:
            if is_docx:
                QMessageBox.information(
                    self,
                    "Word Page Break မတွေ့ပါ",
                    "Word (.docx) ဖိုင်ထဲမှာ Page Break / Section Break မတွေ့တဲ့အတွက် "
                    "စာသားအားလုံးကို Page 1 ထဲ ထည့်ပေးထားပါတယ်။",
                )
            else:
                QMessageBox.information(
                    self,
                    "Page Marker မတွေ့ပါ",
                    "OCR ဖိုင်ထဲမှာ '--- Page N ---' သို့မဟုတ် '## Page N' marker မတွေ့တဲ့အတွက် "
                    "စာသားအားလုံးကို Page 1 ထဲ ထည့်ပေးထားပါတယ်။",
                )
        elif pdf_path is not None and ocr_path is not None and imported_count != pdf_pages:
            src_label = "Word (.docx)" if is_docx else "OCR"
            QMessageBox.information(
                self,
                "စာမျက်နှာအရေအတွက် ကွာဟမှု",
                f"PDF စာမျက်နှာ: {pdf_pages} မျက်နှာ\n"
                f"{src_label} ဖိုင်ထဲက စာမျက်နှာ: {imported_count} မျက်နှာ\n\n"
                "Page number အတိုင်း အနီးစပ်ဆုံး တွဲပေးထားပါတယ်။",
            )

    def _replace_project_ocr(self, ocr_path: Path) -> None:
        """Replace ONLY the right-side OCR/Word text in the open project, keeping PDF & settings."""
        assert self.project is not None
        try:
            pages_html, has_markers, is_docx = self._parse_text_or_docx(ocr_path)
        except Exception as exc:
            QMessageBox.critical(self, "Import Error", f"ဖိုင်ဖွင့်မရပါ:\n{exc}")
            return

        blank_html = page_text_to_html(
            "",
            font_family=self.project.default_font or DEFAULT_FONT_FAMILY,
            font_size_pt=self.project.default_font_size or DEFAULT_FONT_SIZE,
        )
        total = max(self.project.page_count, max(pages_html.keys(), default=0))
        self.project.page_count = total
        self.project.ocr_path = str(ocr_path.resolve())
        for slot in range(1, total + 1):
            state = self.project.pages.get(slot)
            if state is None:
                state = PageState(pdf_page=None)
                self.project.pages[slot] = state
            state.html = pages_html.get(slot, blank_html)

        self._sync_page_count_widgets()
        self._rebuild_page_list()
        self._update_progress_label()
        self._dirty = True
        self.go_to_page(
            min(self.project.current_page, max(0, total - 1)), save_previous=False
        )
        self._perform_autosave()
        self.statusBar().showMessage(
            f"စာသားဘက်ကို {ocr_path.name} ဖြင့် ပြောင်းထည့်ပြီးပါပြီ (PDF မပြောင်းလဲပါ)။",
            4500,
        )
        if not has_markers:
            QMessageBox.information(
                self,
                "Page Break / Marker မတွေ့ပါ",
                "ဖိုင်ထဲမှာ Page Break / Page Marker မတွေ့တဲ့အတွက် စာသားအားလုံးကို Page 1 ထဲ ထည့်ပေးထားပါတယ်။",
            )

    def _replace_project_pdf(self, pdf_path: Path) -> None:
        """Replace ONLY the left-side PDF in the open project, keeping all edited text."""
        assert self.project is not None
        try:
            pdf_pages = self.pdf_viewer.open_pdf(pdf_path)
        except Exception as exc:
            QMessageBox.critical(self, "Import Error", f"PDF ဖွင့်မရပါ:\n{exc}")
            return

        blank_html = page_text_to_html(
            "",
            font_family=self.project.default_font or DEFAULT_FONT_FAMILY,
            font_size_pt=self.project.default_font_size or DEFAULT_FONT_SIZE,
        )
        self.project.pdf_path = str(pdf_path.resolve())
        total = max(self.project.page_count, pdf_pages)
        self.project.page_count = total
        for slot in range(1, total + 1):
            state = self.project.pages.get(slot)
            if state is None:
                self.project.pages[slot] = PageState(
                    html=blank_html, pdf_page=slot if slot <= pdf_pages else None
                )
            elif state.pdf_page is None and not state.image_path and slot <= pdf_pages:
                state.pdf_page = slot

        self._sync_page_count_widgets()
        self._rebuild_page_list()
        self._update_progress_label()
        self._dirty = True
        self.go_to_page(
            min(self.project.current_page, max(0, total - 1)), save_previous=False
        )
        self._perform_autosave()
        self.statusBar().showMessage(
            f"PDF ဖိုင်ကို {pdf_path.name} ဖြင့် ပြောင်းထည့်ပြီးပါပြီ (စာသားများ မပြောင်းလဲပါ)။",
            4500,
        )

    def open_project_dialog(self) -> None:
        self._flush_current_page_and_save()
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Open Proofread Project",
            "",
            f"Lexo Proofread Project (*{PROJECT_EXTENSION});;JSON Files (*.json)",
        )
        if path_str:
            self._open_project_file(Path(path_str))

    def _open_project_file(self, path: Path) -> None:
        try:
            project = ProofreadProject.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Open Error", f"Project ဖွင့်မရပါ:\n{exc}")
            return

        if project.pdf_path and not Path(project.pdf_path).is_file():
            new_pdf, _ = QFileDialog.getOpenFileName(
                self,
                "PDF ဖိုင်မတွေ့ပါ — နေရာပြန်ရွေးပေးပါ",
                str(path.parent),
                "PDF Files (*.pdf)",
            )
            if not new_pdf:
                return
            project.pdf_path = str(Path(new_pdf).resolve())
            project.save()

        self._load_project(project)

    def _load_project(self, project: ProofreadProject) -> None:
        if project.pdf_path and Path(project.pdf_path).is_file():
            pdf_pages = self.pdf_viewer.open_pdf(Path(project.pdf_path))
        else:
            self.pdf_viewer.close_pdf()
            self.pdf_viewer.show_message(
                "PDF မထည့်ထားပါ\n\n'📂 Import' မှ PDF ဖိုင်တစ်ခုတည်း ထပ်တွဲနိုင်ပါသည်"
            )
            pdf_pages = 0
        project.ensure_initialized(pdf_pages)
        self.project = project

        self._sync_page_count_widgets()
        self._rebuild_page_list()
        self._update_controls_enabled()
        self._update_progress_label()

        target = max(0, min(project.current_page, max(0, project.page_count - 1)))
        self.go_to_page(target, save_previous=False)

        fallback_name = Path(project.pdf_path or project.ocr_path).name
        proj_name = project.project_path.name if project.project_path else fallback_name
        self.setWindowTitle(f"{project.display_name()} ({proj_name}) — Lexo Proofreader")
        self._rebuild_recent_menu()
        if project.updated_at:
            self._lbl_autosave.setText(f"{proj_name} · Saved {project.updated_at}")

    def _sync_page_count_widgets(self) -> None:
        total = self.project.page_count if self.project is not None else 0
        self._page_spin.blockSignals(True)
        self._page_spin.setRange(1, max(1, total))
        self._page_spin.blockSignals(False)
        self._lbl_page_total.setText(f" / {total} ")

    def open_projects_manager(self) -> None:
        self._flush_current_page_and_save()
        dialog = ProjectsManagerDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_project_path:
            self._open_project_file(dialog.selected_project_path)

    def launch_lexo_gui(self) -> None:
        """Launch Lexo OCR GUI; if not installed, optionally auto-install it on demand."""
        if importlib.util.find_spec("lexo") is None:
            ans = QMessageBox.question(
                self,
                "Lexo OCR App မရှိသေးပါ",
                "ဒီစက်ထဲမှာ Lexo OCR App ကို Install မလုပ်ထားသေးပါ။\n\n"
                "အခုပဲ အလိုအလျောက် Install လုပ်ပြီး Lexo GUI ကို ဖွင့်မလား? "
                "(အင်တာနက် လိုအပ်ပါမည်)\n\n"
                "• Yes = အော်တို Install လုပ်ပြီး ဖွင့်မယ်\n"
                "• No = မလုပ်သေးပါ (Lexo Proofreader ကိုပဲ ဆက်သုံးမယ်)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

            installer = LexoInstallDialog(self)
            if installer.exec() != QDialog.DialogCode.Accepted or not installer.installed_ok:
                return

        python_exe = Path(sys.executable)
        if sys.platform == "win32":
            pythonw = python_exe.with_name("pythonw.exe")
            if pythonw.is_file():
                python_exe = pythonw

        repo_root = Path(__file__).resolve().parents[2]
        cwd = str(repo_root) if (repo_root / "src" / "lexo").is_dir() else str(Path.cwd())
        kwargs: dict[str, object] = {"cwd": cwd}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            subprocess.Popen([str(python_exe), "-m", "lexo.gui.app"], **kwargs)
            self.statusBar().showMessage("Lexo GUI ကို ဖွင့်နေပါတယ်...", 3500)
        except Exception as exc:
            QMessageBox.critical(
                self, "Launch Error", f"Lexo GUI ဖွင့်မရပါ:\n{exc}"
            )

    def _rebuild_recent_menu(self) -> None:
        self._recent_menu.clear()
        entries = load_recent_projects(only_existing=True)
        if not entries:
            empty = QAction("(No recent projects)", self)
            empty.setEnabled(False)
            self._recent_menu.addAction(empty)
            return
        for entry in entries[:10]:
            label = (
                f"{entry.name}  ({entry.done_count}/{entry.page_count} done"
                f" · Page {entry.current_page + 1})"
            )
            act = QAction(label, self)
            act.setToolTip(entry.project_path)
            target_path = Path(entry.project_path)
            act.triggered.connect(lambda _checked=False, p=target_path: self._open_project_file(p))
            self._recent_menu.addAction(act)

    def close_project(self) -> None:
        if self.project is None:
            return
        self._flush_current_page_and_save()
        self.project = None
        self.pdf_viewer.close_pdf()
        self._loading_page = True
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.blockSignals(False)
        self._loading_page = False
        self._page_list.clear()
        self._page_spin.blockSignals(True)
        self._page_spin.setRange(1, 1)
        self._page_spin.setValue(1)
        self._page_spin.blockSignals(False)
        self._lbl_page_total.setText(" / 0 ")
        self._btn_done.setChecked(False)
        self._update_progress_label()
        self._update_controls_enabled()
        self.setWindowTitle("Lexo Proofreader — Side-by-Side PDF & Word Editor")
        self._lbl_autosave.setText("Ready")
        self.statusBar().showMessage("Project ပိတ်ပြီးပါပြီ။", 2500)

    def _format_page_list_label(
        self, idx: int, printed_map: dict[int, int | None] | None = None
    ) -> str:
        assert self.project is not None
        slot = idx + 1
        state = self.project.page_state(idx)
        if state.is_inserted:
            base = "➕ Added 🖼️" if state.image_path else "➕ Added"
        else:
            base = f"Page {state.pdf_page}"
        parts = [base]

        if state.excluded:
            parts.append("[Skipped]")
            return "  ".join(parts)

        if state.chapter_title.strip():
            parts.append("📖")

        if printed_map is not None:
            printed_num = printed_map.get(slot)
            printed_str = (
                self.project.numbering.formatted_for(
                    self.project.numbering.start_pdf_page
                    + (printed_num - self.project.numbering.start_number)
                )
                if printed_num is not None
                else None
            )
        else:
            printed_str = self.project.formatted_number_for_slot(idx)

        if printed_str is not None:
            if state.hide_page_number:
                parts.append(f"[{printed_str} 🚫]")
            else:
                parts.append(f"[{printed_str}]")
        if state.done:
            parts.append("✓")
        return "  ".join(parts)

    def _rebuild_page_list(self) -> None:
        self._page_list.blockSignals(True)
        self._page_list.clear()
        if self.project is not None:
            printed_map = self.project.printed_numbers_by_slot()
            for idx in range(self.project.page_count):
                label = self._format_page_list_label(idx, printed_map)
                self._page_list.addItem(QListWidgetItem(label))
        self._page_list.blockSignals(False)

    def _update_page_list_item(self, idx: int) -> None:
        if self.project is None or idx < 0 or idx >= self._page_list.count():
            return
        item = self._page_list.item(idx)
        if item is not None:
            item.setText(self._format_page_list_label(idx))

    def _sync_page_number_controls(self) -> None:
        if self.project is None:
            self._btn_hide_num.setEnabled(False)
            self._btn_hide_num.setChecked(False)
            self._btn_hide_num.setText("🚫 Hide #")
            self._btn_skip.setEnabled(False)
            self._btn_skip.setChecked(False)
            self._btn_skip.setText("🗑️ Skip")
            self._act_attach_img.setEnabled(False)
            self._act_remove_img.setEnabled(False)
            self._act_delete_page.setEnabled(False)
            self._act_skip_page.setEnabled(False)
            return

        state = self.project.page_state(self.project.current_page)
        printed_str = self.project.formatted_number_for_slot(self.project.current_page)
        if printed_str is None or state.excluded:
            self._btn_hide_num.setEnabled(False)
            self._btn_hide_num.setChecked(False)
            self._btn_hide_num.setText("🚫 Hide #")
        else:
            self._btn_hide_num.setEnabled(True)
            self._btn_hide_num.setChecked(state.hide_page_number)
            if state.hide_page_number:
                self._btn_hide_num.setText(f"🚫 Hidden ({printed_str})")
            else:
                self._btn_hide_num.setText(f"🚫 Hide # ({printed_str})")

        # Skip button applies to PDF pages; inserted pages can be deleted instead
        self._btn_skip.setEnabled(not state.is_inserted)
        self._btn_skip.setChecked(state.excluded)
        self._btn_skip.setText("♻️ Skipped" if state.excluded else "🗑️ Skip")
        self._act_skip_page.setEnabled(not state.is_inserted)

        self._act_attach_img.setEnabled(state.is_inserted)
        self._act_remove_img.setEnabled(state.is_inserted and bool(state.image_path))
        self._act_delete_page.setEnabled(self.project.page_count > 1)

    def open_page_numbering_dialog(self) -> None:
        if self.project is None:
            return
        cur_state = self.project.page_state(self.project.current_page)
        cur_pdf_page = (
            cur_state.pdf_page
            if cur_state.pdf_page is not None
            else self.project.current_page + 1
        )
        dialog = PageNumberingDialog(
            self.project.numbering,
            total_pdf_pages=max(self.pdf_viewer.page_count, self.project.page_count),
            current_pdf_page=cur_pdf_page,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.project.numbering = dialog.build_config()
        self._rebuild_page_list()
        self._page_list.blockSignals(True)
        self._page_list.setCurrentRow(self.project.current_page)
        self._page_list.blockSignals(False)
        self._sync_page_number_controls()
        self._dirty = True
        self._perform_autosave()
        if self.project.numbering.enabled:
            self.statusBar().showMessage(
                f"Page Numbering: PDF {self.project.numbering.start_pdf_page}"
                f" → {self.project.numbering.formatted_for(self.project.numbering.start_pdf_page)}"
                f" ({style_label(self.project.numbering.style)})",
                4000,
            )
        else:
            self.statusBar().showMessage("စာမျက်နှာနံပါတ် ပိတ်ထားပါပြီ။", 3000)

    def open_clean_headers_dialog(self) -> None:
        if self.project is None:
            return
        self._store_current_editor_html()
        selected = self.editor.textCursor().selectedText().replace("\u2029", "\n").strip()
        # Keep only single-line selection as initial header phrase
        initial_phrase = selected.splitlines()[0].strip() if selected else ""
        dialog = CleanHeadersDialog(
            self.project,
            initial_phrase=initial_phrase,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        # Reload current page into editor and auto-save
        cur_state = self.project.page_state(self.project.current_page)
        self._loading_page = True
        self.editor.blockSignals(True)
        self.editor.setHtml(cur_state.html)
        self.editor.blockSignals(False)
        self._loading_page = False
        self._dirty = True
        self._perform_autosave()
        self.statusBar().showMessage(
            f"Header ရှင်းပြီးပါပြီ: {dialog.cleaned_pages_count} မျက်နှာ မှ "
            f"{dialog.cleaned_lines_count} လိုင်း ဖျက်ပြီးပါပြီ။",
            5000,
        )

    def open_chapter_header_dialog(self) -> None:
        if self.project is None:
            return
        self._store_current_editor_html()
        selected = self.editor.textCursor().selectedText().replace("\u2029", "\n").strip()
        initial_title = selected.splitlines()[0].strip() if selected else ""
        dialog = ChapterHeaderDialog(
            self.project,
            current_slot_0=self.project.current_page,
            initial_title=initial_title,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.changed:
            self._rebuild_page_list()
            self._page_list.blockSignals(True)
            self._page_list.setCurrentRow(self.project.current_page)
            self._page_list.blockSignals(False)
            self._sync_page_number_controls()
            self._dirty = True
            self._perform_autosave()
            cur_title = self.project.page_state(self.project.current_page).chapter_title
            if cur_title:
                self.statusBar().showMessage(
                    f"အခန်းခေါင်းစီး သတ်မှတ်ပြီး: 📖 {cur_title}", 4000
                )
            else:
                self.statusBar().showMessage("ဒီစာမျက်နှာ၏ အခန်းခေါင်းစီး ဖယ်ရှားပြီးပါပြီ။", 3000)

        if dialog.jump_to_slot_0 is not None:
            self.go_to_page(dialog.jump_to_slot_0)

    def open_in_app_guide(self) -> None:
        dialog = InAppGuideDialog(self)
        dialog.exec()

    def _toggle_current_page_hide_number(self, checked: bool) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        state.hide_page_number = checked
        self._update_page_list_item(self.project.current_page)
        self._sync_page_number_controls()
        self._dirty = True
        self._perform_autosave()

    def _menu_toggle_skip(self) -> None:
        if self.project is None or not self._btn_skip.isEnabled():
            return
        self._btn_skip.toggle()
        self._toggle_current_page_excluded(self._btn_skip.isChecked())

    def _toggle_current_page_excluded(self, checked: bool) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        if state.is_inserted:
            return
        state.excluded = checked
        # Rebuilding page list recalculates all subsequent printed page numbers immediately!
        self._rebuild_page_list()
        self._page_list.blockSignals(True)
        self._page_list.setCurrentRow(self.project.current_page)
        self._page_list.blockSignals(False)
        self._sync_page_number_controls()
        self._update_progress_label()
        self._dirty = True
        self._perform_autosave()
        if checked:
            self.statusBar().showMessage(
                "ဒီစာမျက်နှာကို Skip လုပ်ထားပါပြီ — Word ထဲမထည့်ပါ၊ စာမျက်နှာနံပါတ် မရေတွက်ပါ။",
                4500,
            )
        else:
            self.statusBar().showMessage("ဒီစာမျက်နှာကို ပြန်လည်ထည့်သွင်းပြီးပါပြီ။", 3000)

    def _insert_page_at(self, insert_index_0: int) -> None:
        if self.project is None:
            return
        self._store_current_editor_html()
        blank_html = page_text_to_html(
            "",
            is_markdown=False,
            font_family=self.project.default_font or DEFAULT_FONT_FAMILY,
            font_size_pt=self.project.default_font_size or DEFAULT_FONT_SIZE,
        )
        new_idx = self.project.insert_page(insert_index_0, html=blank_html)
        self._sync_page_count_widgets()
        self._rebuild_page_list()
        self._update_progress_label()
        self._dirty = True
        self.go_to_page(new_idx, save_previous=False)
        self._perform_autosave()
        self.statusBar().showMessage(
            "စာမျက်နှာအသစ် ထပ်ထည့်ပြီးပါပြီ — ဖုန်းဓာတ်ပုံတွဲကြည့်လိုပါက '➕ Page ▾ -> Attach Photo' နှိပ်ပါ။",
            5000,
        )

    def insert_page_after(self) -> None:
        if self.project is None:
            return
        self._insert_page_at(self.project.current_page + 1)

    def insert_page_before(self) -> None:
        if self.project is None:
            return
        self._insert_page_at(self.project.current_page)

    def attach_image_to_current_page(self) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        if not state.is_inserted:
            QMessageBox.information(
                self,
                "Attach Photo",
                "ထပ်ထည့်ထားသော စာမျက်နှာ (Inserted Page) များတွင်သာ ဖုန်းဓာတ်ပုံ တွဲထည့်နိုင်ပါသည်။\n"
                "အရင်ဆုံး '➕ Page ▾ -> Insert Missing Page After/Before' ဖြင့် စာမျက်နှာအသစ်ထည့်ပါ။",
            )
            return
        start_dir = str(Path(self.project.pdf_path).parent)
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Select Photo of Missing Page",
            start_dir,
            "Images (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff);;All Files (*.*)",
        )
        if not path_str:
            return
        state.image_path = str(Path(path_str).resolve())
        self.pdf_viewer.render_image(Path(state.image_path))
        self._update_page_list_item(self.project.current_page)
        self._sync_page_number_controls()
        self._dirty = True
        self._perform_autosave()
        self.statusBar().showMessage(
            f"ပုံတွဲပြီးပါပြီ: {Path(path_str).name}", 3500
        )

    def remove_attached_image(self) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        if not state.is_inserted or not state.image_path:
            return
        state.image_path = ""
        self.pdf_viewer.show_message(
            "➕ ထပ်ထည့်ထားသော စာမျက်နှာ\n\n"
            "ဖုန်းဖြင့်ရိုက်ထားသော ပုံ (.jpg/.png) တွဲကြည့်လိုပါက\n"
            "'➕ Page ▾ -> 🖼️ Attach Photo...' ကို နှိပ်ပါ"
        )
        self._update_page_list_item(self.project.current_page)
        self._sync_page_number_controls()
        self._dirty = True
        self._perform_autosave()

    def delete_current_page(self) -> None:
        if self.project is None or self.project.page_count <= 1:
            return
        state = self.project.page_state(self.project.current_page)
        page_desc = (
            "ထပ်ထည့်ထားသော စာမျက်နှာ"
            if state.is_inserted
            else f"PDF Page {state.pdf_page}"
        )
        ans = QMessageBox.question(
            self,
            "စာမျက်နှာ ဖျက်ရန်",
            f"'{page_desc}' ကို Project ထဲမှ အပြီးဖျက်မှာ သေချာပါသလား?\n\n"
            "(မူရင်း PDF ဖိုင်ကိုတော့ မထိခိုက်ပါ — ခဏဖယ်ထားချင်ရုံဆိုရင် '🗑️ Skip' ကို သုံးနိုင်ပါတယ်)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        idx = self.project.current_page
        if self.project.delete_page(idx):
            self._sync_page_count_widgets()
            self._rebuild_page_list()
            self._update_progress_label()
            self._dirty = True
            self.go_to_page(min(idx, max(0, self.project.page_count - 1)), save_previous=False)
            self._perform_autosave()
            self.statusBar().showMessage(f"'{page_desc}' ကို ဖျက်ပြီးပါပြီ။", 3500)

    def shift_text_up_from_current(self) -> None:
        """Delete current page text and pull subsequent pages' text up (PDF stays fixed)."""
        if self.project is None or self.project.page_count <= 1:
            return
        idx = self.project.current_page
        if idx >= self.project.page_count - 1:
            QMessageBox.information(
                self, "နောက်ဆုံးစာမျက်နှာ", "နောက်ထပ် စာမျက်နှာ မရှိတော့ပါ။"
            )
            return

        ans = QMessageBox.question(
            self,
            "စာသားဖျက်ပြီး နောက်စာမျက်နှာ အစားထိုးရန်",
            f"Page {idx + 1} ၏ စာသားကို ဖျက်ပြီး Page {idx + 2} မှ နောက်ဆုံးစာမျက်နှာအထိ "
            "စာသားများကို အစဉ်အတိုင်း အပေါ်သို့ (၁ မျက်နှာစီ) အစားထိုးရွှေ့မှာ သေချာပါသလား?\n\n"
            "(ဘယ်ဘက် PDF စာမျက်နှာများ မပြောင်းလဲပါ — ညာဘက်စာသားများသာ အပေါ်သို့ ရွှေ့ပါမည်)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._store_current_editor_html()
        blank_html = page_text_to_html(
            "",
            font_family=self.project.default_font or DEFAULT_FONT_FAMILY,
            font_size_pt=self.project.default_font_size or DEFAULT_FONT_SIZE,
        )
        shifted = self.project.shift_text_up(idx, blank_html=blank_html)
        self._dirty = True
        self.go_to_page(idx, save_previous=False)
        self._perform_autosave()
        self.statusBar().showMessage(
            f"Page {idx + 1} ကို နောက်စာမျက်နှာစာသားများဖြင့် အစားထိုးပြီးပါပြီ ({shifted} မျက်နှာ ရွှေ့ပြီး)။",
            4500,
        )

    def shift_text_down_from_current(self) -> None:
        """Insert a blank text page here and push subsequent text down (PDF stays fixed)."""
        if self.project is None:
            return
        idx = self.project.current_page
        ans = QMessageBox.question(
            self,
            "စာသားအလွတ်ထည့်ပြီး နောက်သို့ရွှေ့ရန်",
            f"Page {idx + 1} တွင် စာသားအလွတ်ထည့်ပြီး လက်ရှိ Page {idx + 1} မှစ၍ "
            "စာသားများကို အောက်သို့ (၁ မျက်နှာစီ) ရွှေ့မှာ သေချာပါသလား?\n\n"
            "(ဘယ်ဘက် PDF စာမျက်နှာများ မပြောင်းလဲပါ)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._store_current_editor_html()
        blank_html = page_text_to_html(
            "",
            font_family=self.project.default_font or DEFAULT_FONT_FAMILY,
            font_size_pt=self.project.default_font_size or DEFAULT_FONT_SIZE,
        )
        shifted = self.project.shift_text_down(idx, blank_html=blank_html)
        self._sync_page_count_widgets()
        self._rebuild_page_list()
        self._update_progress_label()
        self._dirty = True
        self.go_to_page(idx, save_previous=False)
        self._perform_autosave()
        self.statusBar().showMessage(
            f"Page {idx + 1} တွင် စာသားအလွတ်ထည့်ပြီး {shifted} မျက်နှာကို အောက်သို့ ရွှေ့ပြီးပါပြီ။",
            4500,
        )

    def _update_empty_page_banner(self) -> None:
        if self.project is None or self.project.current_page >= self.project.page_count - 1:
            self._empty_page_banner.hide()
            return
        is_empty = not self.editor.toPlainText().strip()
        self._empty_page_banner.setVisible(is_empty)

    def _on_page_list_context_menu(self, pos) -> None:
        if self.project is None:
            return
        item = self._page_list.itemAt(pos)
        if item is not None:
            row = self._page_list.row(item)
            if row != self.project.current_page:
                self.go_to_page(row)
        menu = QMenu(self)
        menu.addAction(self._act_insert_before)
        menu.addAction(self._act_insert_after)
        menu.addSeparator()
        menu.addAction(self._act_attach_img)
        menu.addAction(self._act_remove_img)
        menu.addSeparator()
        menu.addAction(self._act_chapter_header)
        menu.addSeparator()
        menu.addAction(self._act_shift_text_up)
        menu.addAction(self._act_shift_text_down)
        menu.addSeparator()
        menu.addAction(self._act_skip_page)
        menu.addAction(self._act_delete_page)
        menu.exec(self._page_list.mapToGlobal(pos))

    def _update_controls_enabled(self) -> None:
        has_proj = self.project is not None
        for w in (
            self._btn_save_tb,
            self._btn_first,
            self._btn_prev,
            self._page_spin,
            self._btn_next,
            self._btn_last,
            self._btn_done,
            self._btn_page_numbers,
            self._btn_insert_menu,
            self._btn_export,
            self.editor,
        ):
            w.setEnabled(has_proj)
        for act in (
            self._act_save,
            self._act_save_as,
            self._act_export,
            self._act_close_project,
            self._act_insert_before,
            self._act_insert_after,
            self._act_page_numbers,
            self._act_clean_headers,
            self._act_chapter_header,
            self._act_shift_text_up,
            self._act_shift_text_down,
        ):
            act.setEnabled(has_proj)
        if not has_proj:
            self._sync_page_number_controls()

    # ------------------------------------------------------------------ Page navigation

    def go_to_page(self, index: int, *, save_previous: bool = True) -> None:
        if self.project is None or self.project.page_count == 0:
            return
        if save_previous:
            self._store_current_editor_html()
            self._perform_autosave()

        index = max(0, min(index, self.project.page_count - 1))
        self.project.current_page = index

        # Load page state and render left pane (PDF page OR attached phone photo OR placeholder)
        state = self.project.page_state(index)
        if state.is_inserted:
            if state.image_path:
                self.pdf_viewer.render_image(Path(state.image_path))
            else:
                self.pdf_viewer.show_message(
                    "➕ ထပ်ထည့်ထားသော စာမျက်နှာ\n\n"
                    "ဖုန်းဖြင့်ရိုက်ထားသော ပုံ (.jpg/.png) တွဲကြည့်လိုပါက\n"
                    "'➕ Page ▾ -> 🖼️ Attach Photo...' ကို နှိပ်ပါ"
                )
        elif state.pdf_page is not None and self.pdf_viewer.page_count > 0:
            self.pdf_viewer.render_page(state.pdf_page - 1)
        else:
            self.pdf_viewer.show_message(
                "PDF စာမျက်နှာ မရှိပါ\n\n'📂 Import' မှ PDF ဖိုင်တစ်ခုတည်း ထပ်တွဲနိုင်ပါသည်"
            )

        # Load rich HTML on the right
        self._loading_page = True
        self.editor.blockSignals(True)
        self.editor.setHtml(state.html)
        self.editor.blockSignals(False)
        self._loading_page = False

        # Sync navigation controls
        self._page_spin.blockSignals(True)
        self._page_spin.setValue(index + 1)
        self._page_spin.blockSignals(False)

        self._page_list.blockSignals(True)
        self._page_list.setCurrentRow(index)
        self._page_list.blockSignals(False)

        self._btn_done.setChecked(state.done)
        self._sync_page_number_controls()
        self._btn_prev.setEnabled(index > 0)
        self._btn_first.setEnabled(index > 0)
        self._btn_next.setEnabled(index < self.project.page_count - 1)
        self._btn_last.setEnabled(index < self.project.page_count - 1)
        self._sync_toolbar_to_cursor()
        self._update_empty_page_banner()

    def prev_page(self) -> None:
        if self.project is not None and self.project.current_page > 0:
            self.go_to_page(self.project.current_page - 1)

    def next_page(self) -> None:
        if (
            self.project is not None
            and self.project.current_page < self.project.page_count - 1
        ):
            self.go_to_page(self.project.current_page + 1)

    def _go_last_page(self) -> None:
        if self.project is not None:
            self.go_to_page(self.project.page_count - 1)

    def _on_spin_changed(self, value: int) -> None:
        if self.project is not None:
            target = value - 1
            if target != self.project.current_page:
                self.go_to_page(target)

    def _on_page_list_selected(self, row: int) -> None:
        if self.project is not None and row >= 0 and row != self.project.current_page:
            self.go_to_page(row)

    def _toggle_page_list(self, checked: bool) -> None:
        self._page_list.setVisible(checked)

    def _toggle_current_page_done(self, checked: bool) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        state.done = checked
        self._update_page_list_item(self.project.current_page)
        self._update_progress_label()
        self._dirty = True
        self._perform_autosave()

    def _shortcut_toggle_done(self) -> None:
        if self.project is None:
            return
        self._btn_done.toggle()
        self._toggle_current_page_done(self._btn_done.isChecked())

    def _update_progress_label(self) -> None:
        if self.project is None:
            self._lbl_progress.setText(" Done: 0 / 0 ")
            return
        skipped = self.project.excluded_count()
        extra = f" · Skipped: {skipped}" if skipped > 0 else ""
        self._lbl_progress.setText(
            f" ✓{self.project.done_count()}/{self.project.active_page_count()}{extra} "
        )

    # ------------------------------------------------------------------ Auto-save

    def _store_current_editor_html(self) -> None:
        if self.project is None:
            return
        state = self.project.page_state(self.project.current_page)
        state.html = self.editor.toHtml()

    def _on_editor_text_changed(self) -> None:
        if self._loading_page or self.project is None:
            return
        self._dirty = True
        self._lbl_autosave.setText("Editing...")
        self._update_empty_page_banner()
        self._autosave_timer.start()

    def _perform_autosave(self) -> None:
        if self.project is None or not self._dirty:
            return
        self._store_current_editor_html()
        try:
            self.project.save()
            self._dirty = False
            self._lbl_autosave.setText(f"Auto-saved {self.project.updated_at}")
        except OSError as exc:
            self._lbl_autosave.setText(f"Save failed: {exc}")

    def _flush_current_page_and_save(self) -> None:
        if self.project is None:
            return
        self._autosave_timer.stop()
        self._store_current_editor_html()
        try:
            self.project.save()
            self._dirty = False
            self._lbl_autosave.setText(f"Saved {self.project.updated_at}")
        except OSError:
            pass

    def save_now(self) -> None:
        if self.project is None:
            return
        self._dirty = True
        self._flush_current_page_and_save()
        saved_name = self.project.project_path.name if self.project.project_path else ""
        self.statusBar().showMessage(f"Project သိမ်းပြီးပါပြီ ({saved_name})", 3000)

    def save_project_as(self) -> None:
        if self.project is None:
            return
        self._store_current_editor_html()
        default_path = (
            self.project.project_path
            if self.project.project_path is not None
            else Path(self.project.pdf_path).with_name(
                f"{Path(self.project.pdf_path).stem}{PROJECT_EXTENSION}"
            )
        )
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Save Project As",
            str(default_path),
            f"Lexo Proofread Project (*{PROJECT_EXTENSION});;JSON Files (*.json)",
        )
        if not path_str:
            return
        target = Path(path_str)
        if not target.name.lower().endswith(PROJECT_EXTENSION):
            if target.suffix.lower() == ".json":
                target = target.with_name(f"{target.stem}{PROJECT_EXTENSION}")
            else:
                target = target.with_name(f"{target.name}{PROJECT_EXTENSION}")
        try:
            saved = self.project.save(target)
            self._dirty = False
            self.setWindowTitle(
                f"{self.project.display_name()} ({saved.name}) — Lexo Proofreader"
            )
            self._lbl_autosave.setText(f"{saved.name} · Saved {self.project.updated_at}")
            self._rebuild_recent_menu()
            self.statusBar().showMessage(f"Project ကို သိမ်းပြီးပါပြီ: {saved}", 3500)
        except OSError as exc:
            QMessageBox.critical(self, "Save Error", f"Project သိမ်းမရပါ:\n{exc}")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._flush_current_page_and_save()
        self.pdf_viewer.close_pdf()
        super().closeEvent(event)

    # ------------------------------------------------------------------ Word-style formatting

    def _merge_char_format(self, fmt: QTextCharFormat) -> None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        cursor.mergeCharFormat(fmt)
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _toggle_bold(self) -> None:
        fmt = QTextCharFormat()
        is_bold = self.editor.fontWeight() >= QFont.Weight.Bold
        fmt.setFontWeight(QFont.Weight.Normal if is_bold else QFont.Weight.Bold)
        self._merge_char_format(fmt)
        self._sync_toolbar_to_cursor()

    def _toggle_italic(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(not self.editor.fontItalic())
        self._merge_char_format(fmt)
        self._sync_toolbar_to_cursor()

    def _toggle_underline(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(not self.editor.fontUnderline())
        self._merge_char_format(fmt)
        self._sync_toolbar_to_cursor()

    def _apply_font_family(self, family: str) -> None:
        if not family:
            return
        fmt = QTextCharFormat()
        fmt.setFontFamilies([family])
        self._merge_char_format(fmt)

    def _apply_font_size(self, size_text: str) -> None:
        try:
            size = float(size_text)
        except ValueError:
            return
        if size <= 0:
            return
        fmt = QTextCharFormat()
        fmt.setFontPointSize(size)
        self._merge_char_format(fmt)

    def _isolate_selected_lines_as_blocks(self, cursor: QTextCursor) -> QTextCursor:
        """Split soft <br/> (U+2028) breaks around the selected line(s) into real paragraphs.

        This ensures paragraph-level styles (Heading, Alignment, Quick Style Presets) apply
        ONLY to the selected line/paragraph even in pages imported with <br/> line breaks.
        """
        doc = self.editor.document()
        sel_start = cursor.selectionStart()
        sel_end = cursor.selectionEnd()

        start_block = doc.findBlock(sel_start)
        end_block = doc.findBlock(sel_end)

        start_rel = max(0, sel_start - start_block.position())
        start_text = start_block.text()
        prev_br = start_text.rfind("\u2028", 0, start_rel)
        if prev_br != -1:
            split_before_pos: int | None = start_block.position() + prev_br
            line_start = split_before_pos + 1
        else:
            split_before_pos = None
            line_start = start_block.position()

        end_rel = max(0, sel_end - end_block.position())
        end_text = end_block.text()
        next_br = end_text.find("\u2028", end_rel)
        if next_br != -1:
            split_after_pos: int | None = end_block.position() + next_br
            line_end = split_after_pos
        else:
            split_after_pos = None
            line_end = end_block.position() + len(end_text)

        # Replace trailing U+2028 first, then leading U+2028 (both are 1-char -> 1-char swaps)
        if split_after_pos is not None:
            sc = QTextCursor(doc)
            sc.setPosition(split_after_pos)
            sc.setPosition(split_after_pos + 1, QTextCursor.MoveMode.KeepAnchor)
            sc.insertBlock()

        if split_before_pos is not None:
            sc = QTextCursor(doc)
            sc.setPosition(split_before_pos)
            sc.setPosition(split_before_pos + 1, QTextCursor.MoveMode.KeepAnchor)
            sc.insertBlock()

        result = QTextCursor(doc)
        result.setPosition(line_start)
        result.setPosition(line_end, QTextCursor.MoveMode.KeepAnchor)
        return result

    def _apply_heading_style(self, index: int) -> None:
        # 0 = Normal, 1 = Heading 1, 2 = Heading 2, 3 = Heading 3
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()

        block_cursor = self._isolate_selected_lines_as_blocks(cursor)
        block_fmt = block_cursor.blockFormat()
        block_fmt.setHeadingLevel(index)
        block_cursor.mergeBlockFormat(block_fmt)

        char_fmt = QTextCharFormat()
        sizes = {0: DEFAULT_FONT_SIZE, 1: 18.0, 2: 16.0, 3: 14.0}
        char_fmt.setFontPointSize(sizes.get(index, DEFAULT_FONT_SIZE))
        char_fmt.setFontWeight(
            QFont.Weight.Bold if index > 0 else QFont.Weight.Normal
        )
        block_cursor.mergeCharFormat(char_fmt)
        self.editor.setTextCursor(block_cursor)
        self.editor.mergeCurrentCharFormat(char_fmt)

        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()

    def _set_alignment(self, alignment: Qt.AlignmentFlag) -> None:
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        block_cursor = self._isolate_selected_lines_as_blocks(cursor)
        block_fmt = block_cursor.blockFormat()
        block_fmt.setAlignment(alignment)
        block_cursor.mergeBlockFormat(block_fmt)
        self.editor.setTextCursor(block_cursor)
        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()

    def _toggle_list(self, style: QTextListFormat.Style) -> None:
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        block_cursor = self._isolate_selected_lines_as_blocks(cursor)
        current_list = block_cursor.currentList()
        if current_list is not None and current_list.format().style() == style:
            # Remove list formatting
            block_fmt = block_cursor.blockFormat()
            block_fmt.setObjectIndex(-1)
            block_cursor.setBlockFormat(block_fmt)
        else:
            list_fmt = QTextListFormat()
            list_fmt.setStyle(style)
            block_cursor.createList(list_fmt)
        self.editor.setTextCursor(block_cursor)
        cursor.endEditBlock()
        self.editor.setFocus()

    def _reset_to_pyidaungsu_12(self) -> None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.Document)
        fmt = QTextCharFormat()
        fmt.setFontFamilies([DEFAULT_FONT_FAMILY])
        fmt.setFontPointSize(DEFAULT_FONT_SIZE)
        cursor.mergeCharFormat(fmt)
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()

    def _toggle_first_line_indent(self) -> None:
        """Toggle standard book 1-tab (36pt / 0.5 in) first-line indent on selected paragraph(s)."""
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        block_cursor = self._isolate_selected_lines_as_blocks(cursor)
        cur_indent = block_cursor.blockFormat().textIndent()
        new_indent = 0.0 if cur_indent >= 12.0 else 36.0
        bf = QTextBlockFormat()
        bf.setTextIndent(new_indent)
        block_cursor.mergeBlockFormat(bf)
        self.editor.setTextCursor(block_cursor)
        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()

    def _adjust_left_indent(self, delta_pt: float) -> None:
        """Increase or decrease paragraph left indent (for quotes, gathas, sub-items)."""
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        block_cursor = self._isolate_selected_lines_as_blocks(cursor)
        cur_left = block_cursor.blockFormat().leftMargin()
        new_left = max(0.0, min(144.0, cur_left + delta_pt))
        bf = QTextBlockFormat()
        bf.setLeftMargin(new_left)
        block_cursor.mergeBlockFormat(bf)
        self.editor.setTextCursor(block_cursor)
        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()

    def open_paragraph_dialog(self) -> None:
        """Open international book-typesetting Paragraph Settings dialog."""
        if self.project is None:
            return
        cur = self._capture_current_cursor_style()
        dlg = ParagraphFormatDialog(
            alignment=cur.alignment,
            first_line_indent_pt=cur.first_line_indent_pt,
            left_indent_pt=cur.left_indent_pt,
            right_indent_pt=cur.right_indent_pt,
            line_spacing=cur.line_spacing,
            space_before_pt=cur.space_before_pt,
            space_after_pt=cur.space_after_pt,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        vals = dlg.values()

        bf = QTextBlockFormat()
        bf.setAlignment(QT_ALIGN_FROM_KEY.get(vals["alignment"], Qt.AlignmentFlag.AlignLeft))
        bf.setTextIndent(vals["first_line_indent_pt"])
        bf.setLeftMargin(vals["left_indent_pt"])
        bf.setRightMargin(vals["right_indent_pt"])
        bf.setTopMargin(vals["space_before_pt"])
        bf.setBottomMargin(vals["space_after_pt"])
        bf.setLineHeight(
            vals["line_spacing"] * 100.0,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )

        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        if vals["apply_all_body"]:
            doc = self.editor.document()
            block = doc.begin()
            while block.isValid():
                if block.blockFormat().headingLevel() == 0 and block.text().strip():
                    bc = QTextCursor(block)
                    bc.mergeBlockFormat(bf)
                block = block.next()
        else:
            block_cursor = self._isolate_selected_lines_as_blocks(cursor)
            block_cursor.mergeBlockFormat(bf)
            self.editor.setTextCursor(block_cursor)
        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()
        self.statusBar().showMessage("စာပိုဒ်ပုံစံ ညှိပြီးပါပြီ။", 2500)

    def _apply_style_by_index(self, idx: int) -> None:
        if 0 <= idx < len(self._style_presets):
            self.apply_style_preset(self._style_presets[idx])

    def apply_style_preset(self, preset: StylePreset) -> None:
        """Apply a saved StylePreset to the selected line(s)/paragraph(s) only."""
        if self.project is None:
            return
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()

        block_cursor = self._isolate_selected_lines_as_blocks(cursor)

        # Apply block-level heading, alignment, indents, and spacing across all touched blocks
        block_fmt = QTextBlockFormat()
        block_fmt.setHeadingLevel(preset.heading_level)
        qt_align = QT_ALIGN_FROM_KEY.get(preset.alignment, Qt.AlignmentFlag.AlignLeft)
        block_fmt.setAlignment(qt_align)
        block_fmt.setTextIndent(preset.first_line_indent_pt)
        block_fmt.setLeftMargin(preset.left_indent_pt)
        block_fmt.setRightMargin(preset.right_indent_pt)
        block_fmt.setTopMargin(preset.space_before_pt)
        block_fmt.setBottomMargin(preset.space_after_pt)
        block_fmt.setLineHeight(
            preset.line_spacing * 100.0,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )
        block_cursor.mergeBlockFormat(block_fmt)

        # Apply character-level font, size, bold, italic, underline
        char_fmt = QTextCharFormat()
        char_fmt.setFontFamilies([preset.font_family])
        char_fmt.setFontPointSize(preset.font_size_pt)
        char_fmt.setFontWeight(
            QFont.Weight.Bold if preset.bold else QFont.Weight.Normal
        )
        char_fmt.setFontItalic(preset.italic)
        char_fmt.setFontUnderline(preset.underline)
        block_cursor.mergeCharFormat(char_fmt)
        self.editor.setTextCursor(block_cursor)
        self.editor.mergeCurrentCharFormat(char_fmt)

        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_toolbar_to_cursor()
        self.statusBar().showMessage(f"Style သုံးပြီး: {preset.name}", 2000)

    def _capture_current_cursor_style(self) -> StylePreset:
        fmt = self.editor.currentCharFormat()
        bf = self.editor.textCursor().blockFormat()
        families = fmt.fontFamilies()
        family = (
            families[0]
            if isinstance(families, list) and families
            else fmt.font().family() or DEFAULT_FONT_FAMILY
        )
        pt = fmt.fontPointSize() if fmt.fontPointSize() > 0 else DEFAULT_FONT_SIZE
        heading = min(max(0, bf.headingLevel()), 3)
        align = self.editor.alignment()
        if align & Qt.AlignmentFlag.AlignHCenter:
            align_key = "center"
        elif align & Qt.AlignmentFlag.AlignRight:
            align_key = "right"
        elif align & Qt.AlignmentFlag.AlignJustify:
            align_key = "justify"
        else:
            align_key = "left"

        lh = bf.lineHeight()
        prop_type = QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        if bf.lineHeightType() == prop_type and lh > 0:
            line_spacing = round(lh / 100.0, 2)
        else:
            line_spacing = 1.25

        return StylePreset(
            name="",
            heading_level=heading,
            font_family=family,
            font_size_pt=pt,
            bold=fmt.fontWeight() >= QFont.Weight.Bold,
            italic=fmt.fontItalic(),
            underline=fmt.fontUnderline(),
            alignment=align_key,
            first_line_indent_pt=max(0.0, bf.textIndent()),
            left_indent_pt=max(0.0, bf.leftMargin()),
            right_indent_pt=max(0.0, bf.rightMargin()),
            line_spacing=line_spacing,
            space_before_pt=max(0.0, bf.topMargin()),
            space_after_pt=max(0.0, bf.bottomMargin()),
        )

    def save_current_format_as_style(self) -> None:
        captured = self._capture_current_cursor_style()
        dlg = StylePresetEditDialog(captured, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_preset = dlg.build_preset()
        # Replace existing preset with same name, or append
        for i, existing in enumerate(self._style_presets):
            if existing.name == new_preset.name:
                self._style_presets[i] = new_preset
                break
        else:
            self._style_presets.append(new_preset)
        save_style_presets(self._style_presets)
        self._rebuild_quick_styles_bar()
        self.statusBar().showMessage(f"Style အသစ် မှတ်ပြီးပါပြီ: {new_preset.name}", 3000)

    def open_manage_styles_dialog(self) -> None:
        dlg = ManageStylePresetsDialog(self._style_presets, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._style_presets = dlg.presets
        save_style_presets(self._style_presets)
        self._rebuild_quick_styles_bar()
        self.statusBar().showMessage("Style Presets များ သိမ်းပြီးပါပြီ။", 2500)

    def _sync_toolbar_to_cursor(self) -> None:
        fmt = self.editor.currentCharFormat()
        self._btn_bold.setChecked(fmt.fontWeight() >= QFont.Weight.Bold)
        self._btn_italic.setChecked(fmt.fontItalic())
        self._btn_underline.setChecked(fmt.fontUnderline())

        families = fmt.fontFamilies()
        family = families[0] if isinstance(families, list) and families else fmt.font().family()
        if family:
            self._font_combo.blockSignals(True)
            self._font_combo.setEditText(family)
            self._font_combo.blockSignals(False)

        pt = fmt.fontPointSize()
        if pt > 0:
            self._size_combo.blockSignals(True)
            self._size_combo.setCurrentText(f"{pt:g}")
            self._size_combo.blockSignals(False)

        heading = self.editor.textCursor().blockFormat().headingLevel()
        self._style_combo.blockSignals(True)
        self._style_combo.setCurrentIndex(min(max(0, heading), 3))
        self._style_combo.blockSignals(False)

        align = self.editor.alignment()
        self._btn_align_left.setChecked(bool(align & Qt.AlignmentFlag.AlignLeft))
        self._btn_align_center.setChecked(bool(align & Qt.AlignmentFlag.AlignHCenter))
        self._btn_align_right.setChecked(bool(align & Qt.AlignmentFlag.AlignRight))
        self._btn_align_justify.setChecked(bool(align & Qt.AlignmentFlag.AlignJustify))
        self._btn_first_indent.setChecked(
            self.editor.textCursor().blockFormat().textIndent() >= 12.0
        )

    # ------------------------------------------------------------------ Find & Replace

    def open_find_replace(self) -> None:
        if self._find_dialog is None:
            self._find_dialog = FindReplaceDialog(self)
            self._find_dialog.find_next_requested.connect(self._find_next)
            self._find_dialog.find_prev_requested.connect(self._find_prev)
            self._find_dialog.replace_one_requested.connect(self._replace_one)
            self._find_dialog.replace_page_requested.connect(self._replace_current_page)
            self._find_dialog.replace_all_pages_requested.connect(self._replace_all_pages)
        selected = self.editor.textCursor().selectedText()
        if selected and "\u2029" not in selected:
            self._find_dialog.find_input.setText(selected)
        self._find_dialog.show()
        self._find_dialog.raise_()
        self._find_dialog.find_input.setFocus()

    def _find_flags(self, match_case: bool, backward: bool = False) -> QTextDocument.FindFlag:
        flags = QTextDocument.FindFlag(0)
        if match_case:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    def _find_next(self, query: str, match_case: bool) -> None:
        if not query or self._find_dialog is None:
            return
        found = self.editor.find(query, self._find_flags(match_case))
        if not found:
            # Wrap to start of current page
            cursor = self.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.editor.setTextCursor(cursor)
            found = self.editor.find(query, self._find_flags(match_case))
        self._find_dialog.set_status(
            "တွေ့ပါပြီ" if found else "ဒီစာမျက်နှာမှာ မတွေ့ပါ"
        )

    def _find_prev(self, query: str, match_case: bool) -> None:
        if not query or self._find_dialog is None:
            return
        found = self.editor.find(query, self._find_flags(match_case, backward=True))
        if not found:
            cursor = self.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.editor.setTextCursor(cursor)
            found = self.editor.find(query, self._find_flags(match_case, backward=True))
        self._find_dialog.set_status(
            "တွေ့ပါပြီ" if found else "ဒီစာမျက်နှာမှာ မတွေ့ပါ"
        )

    def _replace_one(self, query: str, replacement: str, match_case: bool) -> None:
        if not query or self._find_dialog is None:
            return
        cursor = self.editor.textCursor()
        selected = cursor.selectedText()
        matches = (
            selected == query if match_case else selected.lower() == query.lower()
        )
        if matches:
            cursor.insertText(replacement)
            self._find_dialog.set_status("၁ ခု အစားထိုးပြီးပါပြီ")
        self._find_next(query, match_case)

    def _replace_in_qdoc(
        self, doc: QTextDocument, query: str, replacement: str, match_case: bool
    ) -> int:
        flags = self._find_flags(match_case)
        count = 0
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        pos = 0
        while True:
            found = doc.find(query, pos, flags)
            if found.isNull():
                break
            found.insertText(replacement)
            pos = found.position()
            count += 1
        cursor.endEditBlock()
        return count

    def _replace_current_page(
        self, query: str, replacement: str, match_case: bool
    ) -> None:
        if not query or self._find_dialog is None:
            return
        count = self._replace_in_qdoc(
            self.editor.document(), query, replacement, match_case
        )
        self._find_dialog.set_status(f"ဒီစာမျက်နှာမှာ {count} ခု အစားထိုးပြီးပါပြီ")

    def _replace_all_pages(
        self, query: str, replacement: str, match_case: bool
    ) -> None:
        if not query or self.project is None or self._find_dialog is None:
            return
        self._store_current_editor_html()
        total_count = 0
        pages_touched = 0
        for state in self.project.pages.values():
            tmp_doc = QTextDocument()
            tmp_doc.setHtml(state.html)
            replaced = self._replace_in_qdoc(tmp_doc, query, replacement, match_case)
            if replaced > 0:
                state.html = tmp_doc.toHtml()
                total_count += replaced
                pages_touched += 1

        if total_count > 0:
            # Reload current page into editor
            cur_state = self.project.page_state(self.project.current_page)
            self._loading_page = True
            self.editor.blockSignals(True)
            self.editor.setHtml(cur_state.html)
            self.editor.blockSignals(False)
            self._loading_page = False
            self._dirty = True
            self._perform_autosave()

        self._find_dialog.set_status(
            f"တစ်အုပ်လုံး ({pages_touched} မျက်နှာ) မှာ စုစုပေါင်း {total_count} ခု အစားထိုးပြီးပါပြီ"
        )

    # ------------------------------------------------------------------ Export Word

    def export_word_dialog(self) -> None:
        if self.project is None:
            return
        self._flush_current_page_and_save()

        base_path = Path(self.project.pdf_path or self.project.ocr_path)
        default_out = base_path.with_name(f"{base_path.stem}_proofread.docx")
        dialog = ExportDocxDialog(
            default_output=default_out,
            default_font=self.project.default_font or DEFAULT_FONT_FAMILY,
            default_size=self.project.default_font_size or DEFAULT_FONT_SIZE,
            numbering=self.project.numbering,
            hidden_count=self.project.hidden_page_number_count(),
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        out_path, font_name, font_size, page_breaks, num_cfg = dialog.options()
        # Persist any style/position adjustment made in the Export dialog
        self.project.numbering = num_cfg
        self._rebuild_page_list()
        self._page_list.blockSignals(True)
        self._page_list.setCurrentRow(self.project.current_page)
        self._page_list.blockSignals(False)
        self._sync_page_number_controls()
        self._dirty = True
        self._perform_autosave()

        total_pages = max(1, self.project.active_page_count())
        progress_dlg = QProgressDialog(
            f"Word (.docx) ဖိုင်ထုတ်နေပါတယ်... (0 / {total_pages})",
            "",
            0,
            total_pages,
            self,
        )
        progress_dlg.setWindowTitle("Exporting Word (.docx)...")
        progress_dlg.setCancelButton(None)
        progress_dlg.setWindowModality(Qt.WindowModality.WindowModal)
        progress_dlg.setMinimumDuration(0)
        progress_dlg.setValue(0)
        progress_dlg.show()

        worker = _DocxExportWorker(
            self.project,
            out_path,
            default_font=font_name,
            default_size_pt=font_size,
            page_breaks=page_breaks,
            numbering=num_cfg,
        )
        self._export_worker = worker

        def _on_progress(done: int, total: int) -> None:
            progress_dlg.setMaximum(max(1, total))
            progress_dlg.setValue(done)
            if done >= total:
                progress_dlg.setLabelText("Word (.docx) ဖိုင် သိမ်းနေပါတယ်...")
            else:
                progress_dlg.setLabelText(
                    f"Word (.docx) ဖိုင်ထုတ်နေပါတယ်... ({done} / {total})"
                )

        def _on_success(saved_str: str) -> None:
            progress_dlg.close()
            self._export_worker = None
            num_summary = (
                f"PDF {num_cfg.start_pdf_page} → {num_cfg.formatted_for(num_cfg.start_pdf_page)}"
                f" ({style_label(num_cfg.style)}, {position_label(num_cfg.position)})"
                if num_cfg.enabled and num_cfg.position != "none"
                else "မတပ်ပါ"
            )
            QMessageBox.information(
                self,
                "Export အောင်မြင်ပါတယ်",
                f"Word ဖိုင် ထုတ်ပြီးပါပြီ:\n{saved_str}\n\n"
                f"Font: {font_name} ({font_size:g}pt)\n"
                f"Page Break: {'PDF စာမျက်နှာအတိုင်း ခြားထားပါတယ်' if page_breaks else 'မခြားပါ'}\n"
                f"Page Numbers: {num_summary}",
            )

        def _on_failed(err: str) -> None:
            progress_dlg.close()
            self._export_worker = None
            QMessageBox.critical(self, "Export Error", f"Word ဖိုင်ထုတ်မရပါ:\n{err}")

        worker.progress.connect(_on_progress)
        worker.succeeded.connect(_on_success)
        worker.failed.connect(_on_failed)
        worker.start()
