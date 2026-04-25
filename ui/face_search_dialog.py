# ui/face_search_dialog.py

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QWidget, QProgressBar, QListWidget, QListWidgetItem,
    QSplitter, QGroupBox, QSlider, QSpinBox, QCheckBox,
    QGraphicsDropShadowEffect, QFrame
)
from PyQt5.QtCore import (
    Qt, QTimer, pyqtSignal, QThread,
    QPropertyAnimation, QEasingCurve, QSettings
)
from PyQt5.QtGui import QPixmap, QImage, QColor, QFont

import cv2
import numpy as np
import requests
import os

from workers.face_detection_worker import FaceDetectionWorker
from workers.camera_init_worker import CameraInitWorker
from ui.theme import C, GLOBAL_QSS, btn_primary, btn_ghost, similarity_color


# ── Search API thread ─────────────────────────────────────────────────────────

class SearchThread(QThread):
    results_ready = pyqtSignal(list)
    search_failed = pyqtSignal(str)

    def __init__(self, embedding, api_base, radius):
        super().__init__()
        self.embedding = embedding
        self.api_base  = api_base
        self.radius    = radius

    def run(self):
        try:
            resp = requests.post(
                f"{self.api_base}/faces/search-by-face",
                json={
                    "embedding":       self.embedding,
                    "radius":          self.radius,
                    "top_k":           100,
                    "collection_name": "face_embeddings",
                },
                headers={"Content-Type": "application/json"},
                timeout=30,
            )
            if resp.status_code == 200:
                data = resp.json()
                self.results_ready.emit(data.get("data", data.get("results", [])))
            else:
                self.search_failed.emit(f"Search failed ({resp.status_code})")
        except Exception as e:
            self.search_failed.emit(str(e))


# ── Camera widget ─────────────────────────────────────────────────────────────

class CameraWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.camera = None
        self.timer  = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.current_frame = None
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumSize(480, 360)
        self.label.setStyleSheet(f"""
            QLabel {{
                background-color: {C.DARK_BG};
                border-radius: 12px;
                color: {C.TEXT_SECONDARY};
                font-size: 14px;
            }}
        """)
        self.label.setText("📷  Initializing camera…")
        layout.addWidget(self.label)

    def set_camera(self, camera):
        self.camera = camera
        self.timer.start(30)

    def stop_camera(self):
        self.timer.stop()
        if self.camera:
            self.camera.release()
            self.camera = None

    def update_frame(self):
        if not self.camera:
            return
        ret, frame = self.camera.read()
        if ret:
            self.current_frame = frame
            self._display_frame(frame)

    def _display_frame(self, frame):
        rgb  = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        img  = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pix  = QPixmap.fromImage(img).scaled(
            self.label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.label.setPixmap(pix)


# ── Status chip ───────────────────────────────────────────────────────────────

class StatusChip(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setAlignment(Qt.AlignCenter)
        self._base_style = """
            QLabel {{
                border-radius: 14px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 600;
                color: white;
                background-color: {color};
            }}
        """
        self.set_idle()

    def set_idle(self):
        self.setText("Position your face")
        self.setStyleSheet(self._base_style.format(color=C.TEXT_DISABLED))

    def set_detected(self):
        self.setText("● Face detected")
        self.setStyleSheet(self._base_style.format(color=C.SUCCESS))

    def set_warning(self, msg: str = "No face detected"):
        self.setText(f"⚠  {msg}")
        self.setStyleSheet(self._base_style.format(color=C.WARNING))

    def set_searching(self):
        self.setText("Searching…")
        self.setStyleSheet(self._base_style.format(color=C.PRIMARY))


# ── Result list item ──────────────────────────────────────────────────────────

def _make_result_item(filename: str, similarity: float, outlet: str) -> QListWidgetItem:
    pct   = similarity * 100
    short = (filename[:22] + "…") if len(filename) > 25 else filename
    item  = QListWidgetItem(f"{short}\n{pct:.0f}% · {outlet}")
    item.setToolTip(f"{filename}\n{pct:.1f}% similarity\n{outlet}")
    return item


# ── Face Search Dialog ────────────────────────────────────────────────────────

class FaceSearchDialog(QDialog):
    search_completed = pyqtSignal(list)

    def __init__(self, face_detector, resnet, device, api_base, parent=None):
        super().__init__(parent)

        self.face_detector     = face_detector
        self.resnet            = resnet
        self.device            = device
        self.api_base          = api_base
        self.current_embedding = None
        self.settings          = QSettings("FaceSync", "FaceSearch")
        self.search_thread     = None
        self.camera_worker     = None

        self.detection_worker = FaceDetectionWorker(face_detector, resnet, device)
        self.detection_worker.face_detected.connect(self.on_face_detected)
        self.detection_worker.detection_failed.connect(self.on_detection_failed)

        self.setWindowTitle("Face Search — Ownize")
        self.resize(1100, 680)
        self.setMinimumSize(800, 560)
        self.setStyleSheet(GLOBAL_QSS)

        self._init_ui()
        self._setup_animation()
        self._load_settings()

    # ── UI ────────────────────────────────────────────────────────────────────
    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Header ─────────────────────────────────────────────────────────
        header = QWidget()
        header.setFixedHeight(56)
        header.setStyleSheet(f"""
            QWidget {{
                background-color: {C.SURFACE};
                border-bottom: 1px solid {C.BORDER};
            }}
        """)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 0, 24, 0)

        title = QLabel("🔍  Search by Face")
        title.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {C.TEXT}; background: transparent; border: none;")
        hl.addWidget(title)
        hl.addStretch()

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(32, 32)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {C.TEXT_SECONDARY};
                border: none;
                border-radius: 8px;
                font-size: 14px;
            }}
            QPushButton:hover {{
                background: {C.BG};
                color: {C.TEXT};
            }}
        """)
        close_btn.clicked.connect(self.close)
        hl.addWidget(close_btn)
        root.addWidget(header)

        # ── Body ────────────────────────────────────────────────────────────
        body = QWidget()
        body.setStyleSheet(f"background-color: {C.BG};")
        body_h = QHBoxLayout(body)
        body_h.setContentsMargins(24, 20, 24, 20)
        body_h.setSpacing(20)
        root.addWidget(body, stretch=1)

        # LEFT: camera + controls
        left = QWidget()
        left.setStyleSheet(f"""
            QWidget {{
                background-color: {C.SURFACE};
                border-radius: 12px;
                border: 1px solid {C.BORDER};
            }}
        """)
        left_v = QVBoxLayout(left)
        left_v.setContentsMargins(16, 16, 16, 16)
        left_v.setSpacing(12)

        cam_label = QLabel("Live Camera")
        cam_label.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {C.TEXT_SECONDARY}; letter-spacing: 0.5px; background: transparent; border: none;")
        left_v.addWidget(cam_label)

        self.camera_widget = CameraWidget()
        left_v.addWidget(self.camera_widget, stretch=1)

        # Status chip
        self.status_chip = StatusChip()
        left_v.addWidget(self.status_chip, alignment=Qt.AlignHCenter)

        # Settings panel
        settings_frame = QFrame()
        settings_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {C.BG};
                border-radius: 8px;
                border: 1px solid {C.BORDER};
            }}
        """)
        sf_layout = QVBoxLayout(settings_frame)
        sf_layout.setContentsMargins(12, 10, 12, 10)
        sf_layout.setSpacing(8)

        sim_row = QHBoxLayout()
        sim_lbl = QLabel("Similarity")
        sim_lbl.setStyleSheet(f"font-size: 12px; color: {C.TEXT_SECONDARY}; background: transparent; border: none;")
        self.radius_slider = QSlider(Qt.Horizontal)
        self.radius_slider.setRange(70, 90)
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(70, 90)
        self.radius_spin.setFixedWidth(52)
        self.radius_spin.setSuffix("%")
        self.radius_slider.valueChanged.connect(self.radius_spin.setValue)
        self.radius_spin.valueChanged.connect(self.radius_slider.setValue)
        sim_row.addWidget(sim_lbl)
        sim_row.addWidget(self.radius_slider, stretch=1)
        sim_row.addWidget(self.radius_spin)
        sf_layout.addLayout(sim_row)

        self.auto_save = QCheckBox("Auto-save results")
        self.auto_save.setChecked(True)
        sf_layout.addWidget(self.auto_save)
        left_v.addWidget(settings_frame)

        # Search button
        self.search_btn = QPushButton("🔍  Search")
        self.search_btn.setFixedHeight(44)
        self.search_btn.setEnabled(False)
        self.search_btn.setStyleSheet(btn_primary(44))
        self.search_btn.clicked.connect(self.perform_search)
        left_v.addWidget(self.search_btn)

        body_h.addWidget(left, stretch=5)

        # RIGHT: results
        right = QWidget()
        right.setStyleSheet(f"""
            QWidget {{
                background-color: {C.SURFACE};
                border-radius: 12px;
                border: 1px solid {C.BORDER};
            }}
        """)
        right_v = QVBoxLayout(right)
        right_v.setContentsMargins(16, 16, 16, 16)
        right_v.setSpacing(10)

        res_header = QHBoxLayout()
        res_lbl = QLabel("Results")
        res_lbl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {C.TEXT_SECONDARY}; letter-spacing: 0.5px; background: transparent; border: none;")
        self.result_count_lbl = QLabel("")
        self.result_count_lbl.setStyleSheet(f"""
            QLabel {{
                background-color: {C.PRIMARY};
                color: white;
                border-radius: 10px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }}
        """)
        self.result_count_lbl.setVisible(False)
        res_header.addWidget(res_lbl)
        res_header.addStretch()
        res_header.addWidget(self.result_count_lbl)
        right_v.addLayout(res_header)

        self.results_list = QListWidget()
        self.results_list.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                background-color: {C.BG};
                border-radius: 8px;
                padding: 8px 10px;
                margin: 2px 0;
                color: {C.TEXT};
                font-size: 13px;
            }}
            QListWidget::item:hover {{
                background-color: #ECEEF2;
            }}
            QListWidget::item:selected {{
                background-color: {C.PRIMARY};
                color: white;
            }}
        """)
        right_v.addWidget(self.results_list, stretch=1)

        self.progress = QProgressBar()
        self.progress.setFixedHeight(4)
        self.progress.setVisible(False)
        self.progress.setTextVisible(False)
        right_v.addWidget(self.progress)

        # Empty state label
        self.empty_lbl = QLabel("Search results will\nappear here")
        self.empty_lbl.setAlignment(Qt.AlignCenter)
        self.empty_lbl.setStyleSheet(f"color: {C.TEXT_DISABLED}; font-size: 13px; background: transparent; border: none;")
        right_v.addWidget(self.empty_lbl, alignment=Qt.AlignCenter)

        body_h.addWidget(right, stretch=4)

        # Auto capture timer
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.auto_capture)

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    def post_show_init(self):
        self.detection_worker.start()
        self.camera_widget.label.setText("📷  Opening camera…")
        self._start_camera_async()

    def closeEvent(self, event):
        self.auto_timer.stop()
        if self.camera_worker:
            self.camera_worker.stop()
        self.camera_widget.stop_camera()
        self.detection_worker.stop()
        self._save_settings()
        super().closeEvent(event)

    # ── Camera ────────────────────────────────────────────────────────────────
    def _start_camera_async(self):
        self.camera_worker = CameraInitWorker(camera_indices=(0, 1, 2))
        self.camera_worker.camera_ready.connect(self.on_camera_ready)
        self.camera_worker.camera_failed.connect(self.on_camera_failed)
        self.camera_worker.start()

    def on_camera_ready(self, camera):
        self.camera_widget.set_camera(camera)
        self.auto_timer.start(500)
        self.status_chip.set_idle()

    def on_camera_failed(self, error):
        self.camera_widget.label.setText(f"❌  Camera unavailable\n{error}")
        self.status_chip.set_warning("Camera failed")

    # ── Face detection ────────────────────────────────────────────────────────
    def auto_capture(self):
        if self.camera_widget.current_frame is not None:
            self.detection_worker.enqueue_frame(self.camera_widget.current_frame)

    def on_face_detected(self, frame, embedding):
        self.current_embedding = embedding
        self.camera_widget._display_frame(frame)
        self.search_btn.setEnabled(True)
        self.status_chip.set_detected()

    def on_detection_failed(self, msg):
        self.search_btn.setEnabled(False)
        self.status_chip.set_warning(msg)

    # ── Search ────────────────────────────────────────────────────────────────
    def perform_search(self):
        if not self.current_embedding:
            return

        radius = self.radius_spin.value() / 100.0
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.results_list.clear()
        self.empty_lbl.setVisible(False)
        self.result_count_lbl.setVisible(False)
        self.status_chip.set_searching()
        self.search_btn.setEnabled(False)

        self.search_thread = SearchThread(self.current_embedding, self.api_base, radius)
        self.search_thread.results_ready.connect(self.on_search_results)
        self.search_thread.search_failed.connect(self.on_search_failed)
        self.search_thread.finished.connect(self._on_search_finished)
        self.search_thread.start()

    def _on_search_finished(self):
        self.progress.setVisible(False)
        self.search_btn.setEnabled(self.current_embedding is not None)

    def on_search_results(self, results):
        formatted = []
        self.results_list.setUpdatesEnabled(False)
        for r in results:
            filename = r.get("filename") or os.path.basename(r.get("original_path", ""))
            sim      = r.get("similarity", 0)
            outlet   = r.get("outlet_name", "")

            formatted.append({
                "file_path":      r.get("file_path"),
                "filename":       filename,
                "similarity":     sim,
                "outlet_name":    outlet,
                "thumbnail_path": r.get("thumbnail_path"),
                "original_path":  r.get("original_path"),
            })
            self.results_list.addItem(_make_result_item(filename, sim, outlet))

        self.results_list.setUpdatesEnabled(True)
        n = len(formatted)
        self.result_count_lbl.setText(str(n))
        self.result_count_lbl.setVisible(n > 0)
        self.empty_lbl.setVisible(n == 0)
        self.status_chip.set_detected()
        self.search_completed.emit(formatted)

    def on_search_failed(self, msg):
        self.status_chip.set_warning(f"Search failed: {msg}")
        self.empty_lbl.setText(f"Search failed\n{msg}")
        self.empty_lbl.setVisible(True)

    # ── Settings ──────────────────────────────────────────────────────────────
    def _load_settings(self):
        val = self.settings.value("radius", 70, type=int)
        self.radius_slider.setValue(val)
        self.radius_spin.setValue(val)

    def _save_settings(self):
        if self.auto_save.isChecked():
            self.settings.setValue("radius", self.radius_spin.value())

    # ── Animation ─────────────────────────────────────────────────────────────
    def _setup_animation(self):
        self.setWindowOpacity(0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(200)
        anim.setStartValue(0)
        anim.setEndValue(1)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()
        self._anim = anim

    # Legacy compat
    def _create_settings_panel(self):
        pass
