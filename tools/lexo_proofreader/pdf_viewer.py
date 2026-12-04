"""High-DPI PyMuPDF PDF page viewer widget with zoom and drag-to-pan."""

from __future__ import annotations

from pathlib import Path

import fitz
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QMouseEvent, QPixmap, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class _ImageScrollArea(QScrollArea):
    """ScrollArea supporting Ctrl+Wheel zoom and left-drag panning."""

    zoom_requested = Signal(float)  # delta multiplier, e.g., 1.15 or 1/1.15

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dragging = False
        self._drag_origin = QPoint()
        self._scroll_origin = QPoint()
        self.setWidgetResizable(False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("QScrollArea { background-color: #2b2f36; border: none; }")

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoom_requested.emit(1.15)
            elif delta < 0:
                self.zoom_requested.emit(1.0 / 1.15)
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_origin = event.position().toPoint()
            self._scroll_origin = QPoint(
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
            )
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta = event.position().toPoint() - self._drag_origin
            self.horizontalScrollBar().setValue(self._scroll_origin.x() - delta.x())
            self.verticalScrollBar().setValue(self._scroll_origin.y() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class PdfViewerWidget(QWidget):
    """PDF page viewer with Fit Width / Fit Page / Zoom controls."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc: fitz.Document | None = None
        self._page_index: int = 0
        self._zoom: float = 1.0
        self._fit_mode: str = "width"  # "width", "page", or "custom"
        self._source_mode: str = "pdf"  # "pdf", "image", or "message"
        self._attached_image: QImage | None = None
        self._attached_image_path: Path | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Compact PDF toolbar
        bar = QWidget(self)
        bar.setStyleSheet(
            "QWidget { background-color: #f3f4f6; border-bottom: 1px solid #d1d5db; }"
            "QPushButton { padding: 4px 8px; border: 1px solid #d1d5db; border-radius: 4px;"
            " background: #ffffff; color: #1f2937; font-size: 12px; }"
            "QPushButton:hover { background: #e5e7eb; }"
        )
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(8, 5, 8, 5)
        bar_layout.setSpacing(6)

        title = QLabel("PDF စာမျက်နှာ")
        title.setStyleSheet("font-weight: 600; color: #374151; border: none;")
        bar_layout.addWidget(title)
        bar_layout.addStretch()

        self._btn_zoom_out = QPushButton("−")
        self._btn_zoom_out.setToolTip("Zoom Out (Ctrl+-)")
        self._btn_zoom_out.setFixedWidth(28)
        self._btn_zoom_out.clicked.connect(self.zoom_out)

        self._lbl_zoom = QLabel("100%")
        self._lbl_zoom.setStyleSheet("min-width: 44px; color: #374151; border: none;")
        self._lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._btn_zoom_in = QPushButton("+")
        self._btn_zoom_in.setToolTip("Zoom In (Ctrl++)")
        self._btn_zoom_in.setFixedWidth(28)
        self._btn_zoom_in.clicked.connect(self.zoom_in)

        self._btn_fit_width = QPushButton("Fit Width")
        self._btn_fit_width.clicked.connect(self.fit_width)

        self._btn_fit_page = QPushButton("Fit Page")
        self._btn_fit_page.clicked.connect(self.fit_page)

        for widget in (
            self._btn_zoom_out,
            self._lbl_zoom,
            self._btn_zoom_in,
            self._btn_fit_width,
            self._btn_fit_page,
        ):
            bar_layout.addWidget(widget)

        layout.addWidget(bar)

        self._scroll = _ImageScrollArea(self)
        self._scroll.zoom_requested.connect(self._on_wheel_zoom)
        self._scroll.viewport().setCursor(Qt.CursorShape.OpenHandCursor)

        self._label = QLabel("PDF ဖိုင်နှင့် OCR ဖိုင်ကို Import လုပ်ပါ")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setStyleSheet("color: #cbd5e1; font-size: 14px; padding: 24px;")
        self._scroll.setWidget(self._label)
        layout.addWidget(self._scroll, 1)

    @property
    def page_count(self) -> int:
        return len(self._doc) if self._doc is not None else 0

    def open_pdf(self, path: Path) -> int:
        self.close_pdf()
        self._doc = fitz.open(str(path))
        self._page_index = 0
        self._fit_mode = "width"
        self.render_page(0)
        return len(self._doc)

    def close_pdf(self) -> None:
        if self._doc is not None:
            self._doc.close()
            self._doc = None
        self._attached_image = None
        self._attached_image_path = None
        self._source_mode = "message"
        self.show_message("PDF ဖိုင်နှင့် OCR ဖိုင်ကို Import လုပ်ပါ")

    def show_message(self, message: str) -> None:
        self._source_mode = "message"
        self._attached_image = None
        self._attached_image_path = None
        self._label.setPixmap(QPixmap())
        self._label.setText(message)
        self._label.setStyleSheet(
            "color: #cbd5e1; font-size: 14px; padding: 32px; background: transparent;"
        )
        self._label.adjustSize()

    def render_image(self, path: Path) -> bool:
        """Render an attached phone photo (.jpg/.png) with EXIF auto-rotation & zoom."""
        if not path.is_file():
            self.show_message(f"တွဲထားသော ပုံဖိုင် မတွေ့ပါ:\n{path}")
            return False
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        img = reader.read()
        if img.isNull():
            self.show_message(f"ပုံဖိုင် ဖွင့်မရပါ:\n{path.name}")
            return False
        self._source_mode = "image"
        self._attached_image = img
        self._attached_image_path = path
        self._render_current_image(reset_scroll=True)
        return True

    def _render_current_image(self, *, reset_scroll: bool = False) -> None:
        if self._attached_image is None or self._attached_image.isNull():
            return
        img = self._attached_image
        iw, ih = img.width(), img.height()
        if iw <= 0 or ih <= 0:
            return

        viewport = self._scroll.viewport().size()
        avail_w = max(200, viewport.width() - 28)
        avail_h = max(200, viewport.height() - 28)

        if self._fit_mode == "width":
            self._zoom = avail_w / iw
        elif self._fit_mode == "page":
            self._zoom = min(avail_w / iw, avail_h / ih)

        self._zoom = max(0.1, min(4.0, self._zoom))
        self._lbl_zoom.setText(f"{int(round(self._zoom * 100))}%")

        target_w = max(1, int(round(iw * self._zoom)))
        target_h = max(1, int(round(ih * self._zoom)))
        dpr = max(1.0, self.devicePixelRatioF())
        scaled = img.scaled(
            int(round(target_w * dpr)),
            int(round(target_h * dpr)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        qpix = QPixmap.fromImage(scaled)
        qpix.setDevicePixelRatio(dpr)

        self._label.setStyleSheet("background: #ffffff;")
        self._label.setPixmap(qpix)
        self._label.resize(target_w, target_h)
        if reset_scroll:
            self._scroll.verticalScrollBar().setValue(0)

    def render_page(self, index: int) -> None:
        if self._doc is None or len(self._doc) == 0:
            return
        self._source_mode = "pdf"
        self._attached_image = None
        self._attached_image_path = None
        index = max(0, min(index, len(self._doc) - 1))
        self._page_index = index
        page = self._doc[index]
        rect = page.rect

        viewport = self._scroll.viewport().size()
        avail_w = max(200, viewport.width() - 28)
        avail_h = max(200, viewport.height() - 28)

        if self._fit_mode == "width" and rect.width > 0:
            self._zoom = avail_w / rect.width
        elif self._fit_mode == "page" and rect.width > 0 and rect.height > 0:
            self._zoom = min(avail_w / rect.width, avail_h / rect.height)

        self._zoom = max(0.25, min(4.0, self._zoom))
        self._lbl_zoom.setText(f"{int(round(self._zoom * 100))}%")

        dpr = max(1.0, self.devicePixelRatioF())
        matrix = fitz.Matrix(self._zoom * dpr, self._zoom * dpr)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        img = QImage(
            pix.samples,
            pix.width,
            pix.height,
            pix.stride,
            QImage.Format.Format_RGB888,
        ).copy()
        qpix = QPixmap.fromImage(img)
        qpix.setDevicePixelRatio(dpr)

        self._label.setStyleSheet("background: #ffffff;")
        self._label.setPixmap(qpix)
        self._label.resize(int(pix.width / dpr), int(pix.height / dpr))

        # Reset scroll to top on page change
        self._scroll.verticalScrollBar().setValue(0)

    def _rerender_active(self) -> None:
        if self._source_mode == "image":
            self._render_current_image(reset_scroll=False)
        elif self._source_mode == "pdf":
            self.render_page(self._page_index)

    def zoom_in(self) -> None:
        self._fit_mode = "custom"
        self._zoom = min(4.0, self._zoom * 1.15)
        self._rerender_active()

    def zoom_out(self) -> None:
        self._fit_mode = "custom"
        self._zoom = max(0.1, self._zoom / 1.15)
        self._rerender_active()

    def fit_width(self) -> None:
        self._fit_mode = "width"
        self._rerender_active()

    def fit_page(self) -> None:
        self._fit_mode = "page"
        self._rerender_active()

    def _on_wheel_zoom(self, factor: float) -> None:
        self._fit_mode = "custom"
        self._zoom = max(0.1, min(4.0, self._zoom * factor))
        self._rerender_active()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fit_mode in {"width", "page"} and self._source_mode in {"pdf", "image"}:
            self._rerender_active()
