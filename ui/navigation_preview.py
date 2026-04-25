# ui/navigation_preview.py

import os
import logging
import requests
from PyQt5.QtCore import (
    Qt, pyqtSignal, QTimer, QThread, QPropertyAnimation,
    QEasingCurve, QPoint
)
from PyQt5.QtGui import (
    QPixmap, QKeySequence, QColor, QPainter, QBrush, QPen
)
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QCheckBox, QShortcut, QWidget, QSizePolicy,
    QGraphicsOpacityEffect
)

from ui.theme import C, btn_success, similarity_color

logger = logging.getLogger(__name__)


# ── Image loader thread ───────────────────────────────────────────────────────

class ImageLoaderThread(QThread):
    image_loaded  = pyqtSignal(QPixmap)
    loading_failed = pyqtSignal(str)

    def __init__(self, url_or_path):
        super().__init__()
        self.url_or_path = url_or_path
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def run(self):
        if self.cancelled:
            return
        try:
            if self.url_or_path.startswith(('http://', 'https://')):
                self._load_url()
            elif os.path.exists(self.url_or_path):
                self._load_file()
            else:
                self.loading_failed.emit("Image not found")
        except Exception as e:
            if not self.cancelled:
                self.loading_failed.emit(str(e))

    def _load_url(self):
        try:
            response = requests.get(self.url_or_path, timeout=5, stream=True)
            if self.cancelled:
                return
            if response.status_code == 200:
                content = b''
                for chunk in response.iter_content(chunk_size=8192):
                    if self.cancelled:
                        return
                    content += chunk
                if not self.cancelled:
                    pixmap = QPixmap()
                    if pixmap.loadFromData(content) and not pixmap.isNull():
                        self.image_loaded.emit(pixmap)
                    else:
                        self.loading_failed.emit("Invalid image format")
            else:
                self.loading_failed.emit(f"HTTP {response.status_code}")
        except requests.exceptions.Timeout:
            if not self.cancelled:
                self.loading_failed.emit("Download timeout")
        except Exception as e:
            if not self.cancelled:
                self.loading_failed.emit(str(e))

    def _load_file(self):
        try:
            pixmap = QPixmap(self.url_or_path)
            if not self.cancelled and not pixmap.isNull():
                self.image_loaded.emit(pixmap)
            elif not self.cancelled:
                self.loading_failed.emit("Invalid image file")
        except Exception as e:
            if not self.cancelled:
                self.loading_failed.emit(str(e))


# ── Floating arrow button ────────────────────────────────────────────────────

class ArrowButton(QPushButton):
    """Ghost arrow button that floats over the image."""

    def __init__(self, direction: str, parent=None):
        super().__init__(parent)
        self.direction = direction  # "left" or "right"
        self.setFixedSize(48, 48)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none;")
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)

    def fade(self, visible: bool):
        anim = QPropertyAnimation(self._opacity, b"opacity", self)
        anim.setDuration(120)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        anim.setEndValue(1.0 if visible else 0.0)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Circle background
        painter.setBrush(QBrush(QColor(255, 255, 255, 38)))
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1))
        painter.drawEllipse(2, 2, 44, 44)

        # Arrow
        painter.setPen(QPen(QColor(255, 255, 255, 220), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy = 24, 24
        if self.direction == "left":
            points = [QPoint(cx + 6, cy - 8), QPoint(cx - 4, cy), QPoint(cx + 6, cy + 8)]
        else:
            points = [QPoint(cx - 6, cy - 8), QPoint(cx + 4, cy), QPoint(cx - 6, cy + 8)]
        painter.drawPolyline(*points)
        painter.end()


# ── Dot strip navigation ──────────────────────────────────────────────────────

class DotStrip(QWidget):
    dot_clicked = pyqtSignal(int)

    _MAX_DOTS = 12
    _DOT_H    = 6
    _DOT_W_INACTIVE = 6
    _DOT_W_ACTIVE   = 18
    _GAP      = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.total   = 0
        self.current = 0
        self.offset  = 0   # first visible dot index
        self.setFixedHeight(20)
        self.setCursor(Qt.PointingHandCursor)

    def set_state(self, total: int, current: int):
        self.total   = total
        self.current = current
        visible = min(total, self._MAX_DOTS)
        # Scroll window
        if current < self.offset:
            self.offset = current
        elif current >= self.offset + visible:
            self.offset = current - visible + 1
        self._update_width(visible)
        self.update()

    def _update_width(self, visible: int):
        w = (visible - 1) * self._GAP + self._DOT_W_ACTIVE + (visible - 1) * self._DOT_W_INACTIVE
        self.setFixedWidth(max(w, 20))

    def paintEvent(self, event):
        if self.total == 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        visible = min(self.total, self._MAX_DOTS)
        x = 0
        for i in range(visible):
            idx = self.offset + i
            is_active = (idx == self.current)
            w = self._DOT_W_ACTIVE if is_active else self._DOT_W_INACTIVE
            color = QColor(255, 255, 255, 220) if is_active else QColor(255, 255, 255, 80)
            painter.setBrush(QBrush(color))
            painter.setPen(Qt.NoPen)
            y = (self.height() - self._DOT_H) // 2
            painter.drawRoundedRect(x, y, w, self._DOT_H, self._DOT_H // 2, self._DOT_H // 2)
            x += w + self._GAP
        painter.end()

    def mousePressEvent(self, event):
        if self.total == 0:
            return
        visible = min(self.total, self._MAX_DOTS)
        x = 0
        for i in range(visible):
            idx = self.offset + i
            is_active = (idx == self.current)
            w = self._DOT_W_ACTIVE if is_active else self._DOT_W_INACTIVE
            if x <= event.x() <= x + w:
                self.dot_clicked.emit(idx)
                break
            x += w + self._DOT_H


# ── Main dialog ───────────────────────────────────────────────────────────────

class NavigationPreviewDialog(QDialog):
    _global_close_requested = False

    selection_changed  = pyqtSignal(int, bool)
    download_requested = pyqtSignal(list)

    def __init__(self, items_data, start_index=0, parent=None):
        super().__init__(parent)

        if NavigationPreviewDialog._global_close_requested:
            self.reject()
            return

        self.items_data    = items_data
        self.current_index = start_index
        self.temp_files    = []
        self.selection_state = {i: False for i in range(len(items_data))}

        self.is_closing             = False
        self.pending_load_timer     = None
        self.current_loader_thread  = None
        self.ui_update_timer        = None
        self._load_id               = 0
        self.image_cache            = {}
        self.max_cache_size         = 10

        NavigationPreviewDialog._global_close_requested = False

        self.setWindowTitle("Image Preview")
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMaximizeButtonHint)
        self.resize(920, 680)
        self.setMinimumSize(600, 480)

        self._init_ui()
        self._setup_shortcuts()
        self._do_ui_update()

        QTimer.singleShot(80, self.load_current_image)

    # ── Class helpers ────────────────────────────────────────────────────────
    @classmethod
    def reset_global_state(cls):
        cls._global_close_requested = False

    @classmethod
    def set_global_close_state(cls):
        cls._global_close_requested = True

    # ── UI init ──────────────────────────────────────────────────────────────
    def _init_ui(self):
        self.setStyleSheet(f"background-color: {C.DARK_BG};")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header bar ──────────────────────────────────────────────────────
        header = QWidget()
        header.setFixedHeight(52)
        header.setStyleSheet(f"""
            QWidget {{
                background-color: rgba(26,29,35,0.95);
                border-bottom: 1px solid {C.DARK_BORDER};
            }}
        """)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(16, 0, 16, 0)
        h_layout.setSpacing(12)

        self.counter_label = QLabel()
        self.counter_label.setStyleSheet(f"color: {C.TEXT_DISABLED}; font-size: 12px; font-weight: 500; background: transparent; border: none;")

        self.title_label = QLabel()
        self.title_label.setStyleSheet("color: white; font-size: 14px; font-weight: 600; background: transparent; border: none;")
        self.title_label.setAlignment(Qt.AlignCenter)

        self.close_btn = self._icon_btn("✕", tooltip="Close (Esc)")
        self.close_btn.clicked.connect(self.force_close)

        self.download_btn = QPushButton("↓ Download")
        self.download_btn.setFixedHeight(32)
        self.download_btn.setStyleSheet(btn_success(32))
        self.download_btn.clicked.connect(self.download_selected)
        self.download_btn.setEnabled(False)

        h_layout.addWidget(self.counter_label)
        h_layout.addStretch()
        h_layout.addWidget(self.title_label)
        h_layout.addStretch()
        h_layout.addWidget(self.download_btn)
        h_layout.addWidget(self.close_btn)
        root.addWidget(header)

        # ── Image area ──────────────────────────────────────────────────────
        self.image_area = QWidget()
        self.image_area.setStyleSheet(f"background-color: {C.DARK_BG};")
        self.image_area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.image_area.setMouseTracking(True)
        self.image_area.mouseMoveEvent = self._on_mouse_move
        root.addWidget(self.image_area, stretch=1)

        self.image_label = QLabel(self.image_area)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("background: transparent; color: #6B7280; font-size: 14px; border: none;")
        self.image_label.setGeometry(0, 0, 920, 580)

        # Floating arrows
        self.prev_btn = ArrowButton("left",  self.image_area)
        self.next_btn = ArrowButton("right", self.image_area)
        self.prev_btn.clicked.connect(self.safe_previous_image)
        self.next_btn.clicked.connect(self.safe_next_image)

        self._arrows_timer = QTimer(self)
        self._arrows_timer.setSingleShot(True)
        self._arrows_timer.setInterval(1800)
        self._arrows_timer.timeout.connect(self._hide_arrows)

        # ── Bottom bar ──────────────────────────────────────────────────────
        self.bottom_bar = QWidget()
        self.bottom_bar.setFixedHeight(56)
        self.bottom_bar.setStyleSheet(f"""
            QWidget {{
                background-color: rgba(26,29,35,0.92);
                border-top: 1px solid {C.DARK_BORDER};
            }}
        """)
        b_layout = QHBoxLayout(self.bottom_bar)
        b_layout.setContentsMargins(20, 0, 20, 0)
        b_layout.setSpacing(16)

        self.select_cb = QCheckBox("Select")
        self.select_cb.setStyleSheet(f"""
            QCheckBox {{
                color: white;
                font-size: 13px;
                font-weight: 500;
                spacing: 8px;
                background: transparent;
            }}
            QCheckBox::indicator {{
                width: 18px; height: 18px;
                border-radius: 5px;
                border: 2px solid rgba(255,255,255,0.3);
                background: transparent;
            }}
            QCheckBox::indicator:checked {{
                background-color: {C.PRIMARY};
                border-color: {C.PRIMARY};
            }}
            QCheckBox::indicator:hover {{
                border-color: {C.PRIMARY};
            }}
        """)
        self.select_cb.stateChanged.connect(self._on_selection_changed)

        self.similarity_badge = QLabel()
        self.similarity_badge.setFixedHeight(28)
        self.similarity_badge.setAlignment(Qt.AlignCenter)
        self.similarity_badge.setStyleSheet(f"""
            QLabel {{
                color: white;
                border-radius: 14px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 600;
                background-color: {C.SUCCESS};
            }}
        """)

        self.dot_strip = DotStrip()
        self.dot_strip.dot_clicked.connect(self._go_to_index)

        self.outlet_label = QLabel()
        self.outlet_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px; background: transparent; border: none;")

        self.selected_count_label = QLabel()
        self.selected_count_label.setStyleSheet(f"color: {C.PRIMARY}; font-size: 12px; font-weight: 600; background: transparent; border: none;")

        b_layout.addWidget(self.select_cb)
        b_layout.addWidget(self.similarity_badge)
        b_layout.addStretch()
        b_layout.addWidget(self.dot_strip)
        b_layout.addStretch()
        b_layout.addWidget(self.selected_count_label)
        b_layout.addWidget(self.outlet_label)
        root.addWidget(self.bottom_bar)

    def _icon_btn(self, icon: str, tooltip: str = "") -> QPushButton:
        btn = QPushButton(icon)
        btn.setFixedSize(32, 32)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background: rgba(255,255,255,0.08);
                color: rgba(255,255,255,0.7);
                border: none;
                border-radius: 8px;
                font-size: 14px;
            }}
            QPushButton:hover {{
                background: rgba(255,255,255,0.15);
                color: white;
            }}
        """)
        return btn

    # ── Layout event: reposition floating elements ───────────────────────────
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_overlay()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._reposition_overlay)

    def _reposition_overlay(self):
        if not hasattr(self, 'image_area'):
            return
        w = self.image_area.width()
        h = self.image_area.height()
        self.image_label.setGeometry(0, 0, w, h)
        cy = (h - 48) // 2
        self.prev_btn.move(16, cy)
        self.next_btn.move(w - 64, cy)

    # ── Mouse: show arrows on hover ──────────────────────────────────────────
    def _on_mouse_move(self, event):
        self._show_arrows()

    def _show_arrows(self):
        n = len(self.items_data)
        self.prev_btn.fade(self.current_index > 0)
        self.next_btn.fade(self.current_index < n - 1)
        self._arrows_timer.start()

    def _hide_arrows(self):
        self.prev_btn.fade(False)
        self.next_btn.fade(False)

    # ── Keyboard shortcuts ───────────────────────────────────────────────────
    def _setup_shortcuts(self):
        self._shortcuts = []
        pairs = [
            (Qt.Key_Left,   self.safe_previous_image),
            (Qt.Key_Right,  self.safe_next_image),
            (Qt.Key_Escape, self.force_close),
            (Qt.Key_Space,  self._toggle_selection),
        ]
        for key, slot in pairs:
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(slot)
            self._shortcuts.append(sc)

    def _cleanup_shortcuts(self):
        for sc in getattr(self, '_shortcuts', []):
            try:
                sc.setEnabled(False)
                sc.deleteLater()
            except Exception:
                pass
        self._shortcuts = []

    # ── Navigation ───────────────────────────────────────────────────────────
    def safe_previous_image(self):
        if self.is_closing or NavigationPreviewDialog._global_close_requested:
            return
        if self.pending_load_timer and self.pending_load_timer.isActive():
            self.pending_load_timer.stop()
        if self.current_index > 0:
            self.current_index -= 1
            self._schedule_load()

    def safe_next_image(self):
        if self.is_closing or NavigationPreviewDialog._global_close_requested:
            return
        if self.pending_load_timer and self.pending_load_timer.isActive():
            self.pending_load_timer.stop()
        if self.current_index < len(self.items_data) - 1:
            self.current_index += 1
            self._schedule_load()

    def _go_to_index(self, index: int):
        if self.is_closing or index == self.current_index:
            return
        self.current_index = index
        self._schedule_load()

    def _schedule_load(self):
        if not self.pending_load_timer:
            self.pending_load_timer = QTimer(self)
            self.pending_load_timer.setSingleShot(True)
            self.pending_load_timer.timeout.connect(self.load_current_image)
        self.pending_load_timer.start(120)
        self._update_ui_fast()

    # ── Selection ────────────────────────────────────────────────────────────
    def _toggle_selection(self):
        if self.is_closing:
            return
        self.select_cb.setChecked(not self.select_cb.isChecked())

    def _on_selection_changed(self, state):
        if self.is_closing:
            return
        is_selected = (state == Qt.Checked)
        self.selection_state[self.current_index] = is_selected
        self.selection_changed.emit(self.current_index, is_selected)
        self._update_ui_fast()

    # ── UI update ────────────────────────────────────────────────────────────
    def _update_ui_fast(self):
        if self.is_closing or not self.items_data:
            return
        if not self.ui_update_timer:
            self.ui_update_timer = QTimer(self)
            self.ui_update_timer.setSingleShot(True)
            self.ui_update_timer.timeout.connect(self._do_ui_update)
        if not self.ui_update_timer.isActive():
            self.ui_update_timer.start(40)

    def update_ui_info(self):
        self._update_ui_fast()

    def update_ui_info_only(self):
        self._update_ui_fast()

    def _do_ui_update(self):
        if self.is_closing or not self.items_data:
            return
        try:
            item = self.items_data[self.current_index]
            n    = len(self.items_data)

            # Header
            self.counter_label.setText(f"{self.current_index + 1} / {n}")
            filename = item.get('filename', 'Unknown')
            short = filename[:30] + "…" if len(filename) > 30 else filename
            self.title_label.setText(short)

            # Similarity badge
            sim = item.get('similarity', 0) * 100
            color = similarity_color(sim)
            self.similarity_badge.setText(f"{sim:.0f}% match")
            self.similarity_badge.setStyleSheet(f"""
                QLabel {{
                    color: white;
                    border-radius: 14px;
                    padding: 0 12px;
                    font-size: 12px;
                    font-weight: 600;
                    background-color: {color};
                }}
            """)

            # Outlet
            outlet = item.get('outlet_name', '')
            self.outlet_label.setText(f"📍 {outlet}" if outlet else "")

            # Dot strip
            self.dot_strip.set_state(n, self.current_index)

            # Checkbox
            self.select_cb.blockSignals(True)
            self.select_cb.setChecked(self.selection_state.get(self.current_index, False))
            self.select_cb.blockSignals(False)

            # Selected count + download button
            sel_count = sum(self.selection_state.values())
            if sel_count:
                self.selected_count_label.setText(f"{sel_count} selected")
                self.download_btn.setText(f"↓ Download ({sel_count})")
                self.download_btn.setEnabled(True)
            else:
                self.selected_count_label.setText("")
                self.download_btn.setText("↓ Download")
                self.download_btn.setEnabled(False)

            # Arrow visibility hint (no fade, just enable)
            self.prev_btn.setEnabled(self.current_index > 0)
            self.next_btn.setEnabled(self.current_index < n - 1)

        except Exception as e:
            logger.error(f"UI update error: {e}")

    # ── Image loading ─────────────────────────────────────────────────────────
    def load_current_image(self):
        if self.is_closing or NavigationPreviewDialog._global_close_requested or not self.items_data:
            return

        if self.current_loader_thread and self.current_loader_thread.isRunning():
            self.current_loader_thread.cancel()
            self.current_loader_thread.quit()

        self._load_id += 1
        load_id = self._load_id

        try:
            item = self.items_data[self.current_index]
            url  = item.get('thumbnail', '') or item.get('original', '')

            if not url:
                self.image_label.setText("No image available")
                self._do_ui_update()
                return

            cache_key = f"{self.current_index}_{url}"
            if cache_key in self.image_cache:
                self._display_pixmap(self.image_cache[cache_key])
                self._do_ui_update()
                return

            self.image_label.clear()
            self.image_label.setText("Loading…")

            self.current_loader_thread = ImageLoaderThread(url)
            self.current_loader_thread.image_loaded.connect(
                lambda px, lid=load_id: self._on_image_loaded(px, lid)
            )
            self.current_loader_thread.loading_failed.connect(
                lambda msg, lid=load_id: self._on_image_failed(msg, lid)
            )
            self.current_loader_thread.finished.connect(
                lambda lid=load_id: self._on_loading_finished(lid)
            )
            self.current_loader_thread.start()

        except Exception as e:
            logger.error(f"Load error: {e}")
            self.image_label.setText(f"Error: {e}")

    def _on_image_loaded(self, pixmap, load_id):
        if load_id != self._load_id or self.is_closing or NavigationPreviewDialog._global_close_requested:
            return
        item = self.items_data[self.current_index]
        url  = item.get('thumbnail', '') or item.get('original', '')
        key  = f"{self.current_index}_{url}"
        if len(self.image_cache) >= self.max_cache_size:
            del self.image_cache[next(iter(self.image_cache))]
        self.image_cache[key] = pixmap
        self._display_pixmap(pixmap)

    def _on_image_failed(self, msg, load_id):
        if load_id != self._load_id or self.is_closing:
            return
        self.image_label.setText(f"Could not load image\n{msg}")

    def _on_loading_finished(self, load_id):
        if load_id != self._load_id:
            return
        self._do_ui_update()

    def _display_pixmap(self, pixmap):
        if self.is_closing or pixmap.isNull():
            return
        area_w = self.image_label.width()  or 800
        area_h = self.image_label.height() or 560
        max_w  = max(area_w - 40, 200)
        max_h  = max(area_h - 40, 200)
        if pixmap.width() > max_w or pixmap.height() > max_h:
            pixmap = pixmap.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if not NavigationPreviewDialog._global_close_requested:
            self.image_label.setPixmap(pixmap)

    # ── Close ─────────────────────────────────────────────────────────────────
    def force_close(self):
        NavigationPreviewDialog.set_global_close_state()
        self.is_closing = True
        self._cancel_all()
        self.reject()

    def _cancel_all(self):
        for t in (self.pending_load_timer, getattr(self, 'initial_load_timer', None),
                  self.ui_update_timer, self._arrows_timer):
            if t:
                try:
                    t.stop()
                except Exception:
                    pass
        if self.current_loader_thread and self.current_loader_thread.isRunning():
            self.current_loader_thread.cancel()
            self.current_loader_thread.quit()

    def closeEvent(self, event):
        NavigationPreviewDialog.set_global_close_state()
        self.is_closing = True
        self._cancel_all()
        self._cleanup_shortcuts()
        self.image_cache.clear()
        for f in getattr(self, 'temp_files', []):
            try:
                if os.path.exists(f):
                    os.unlink(f)
            except Exception:
                pass
        event.accept()

    # ── Download ──────────────────────────────────────────────────────────────
    def get_selected_items(self):
        result = []
        for idx, selected in self.selection_state.items():
            if selected and idx < len(self.items_data):
                d = self.items_data[idx].copy()
                d['url_or_path'] = d.get('original', '') or d.get('thumbnail', '')
                result.append({'index': idx, 'data': d})
        return result

    def download_selected(self):
        if self.is_closing:
            return
        items = self.get_selected_items()
        if not items:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.information(self, "Download", "No images selected.")
            return
        self.download_requested.emit(items)

    # ── Compat aliases (used by explorer_window) ──────────────────────────────
    def previous_image(self):
        self.safe_previous_image()

    def next_image(self):
        self.safe_next_image()

    def safe_selection_changed(self, state):
        if not self.is_closing:
            self._on_selection_changed(state)

    def cancel_all_operations(self):
        self._cancel_all()
