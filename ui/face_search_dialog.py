# ui/face_search_dialog.py

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QWidget, QProgressBar, QListWidget, QListWidgetItem,
    QSplitter, QGroupBox, QSlider, QSpinBox, QCheckBox
)
from PyQt5.QtCore import (
    Qt, QTimer, pyqtSignal, QThread, QPropertyAnimation,
    QEasingCurve, QSettings
)
from PyQt5.QtGui import QPixmap, QImage
import cv2
import numpy as np
import requests
import os

# ✅ NEW WORKER
from workers.face_detection_worker import FaceDetectionWorker


# ============================
# SEARCH API THREAD
# ============================
class SearchThread(QThread):
    results_ready = pyqtSignal(list)
    search_failed = pyqtSignal(str)

    def __init__(self, embedding, api_base, radius=0.7):
        super().__init__()
        self.embedding = embedding
        self.api_base = api_base
        self.radius = radius

    def run(self):
        try:
            response = requests.post(
                f"{self.api_base}/faces/search-by-face",
                json={
                    "embedding": self.embedding,
                    "radius": self.radius,
                    "top_k": 100,
                    "collection_name": "face_embeddings",
                },
                timeout=30,
                headers={"Content-Type": "application/json"},
            )

            if response.status_code == 200:
                data = response.json()
                results = data.get("data", data.get("results", []))
                self.results_ready.emit(results)
            else:
                self.search_failed.emit(f"Search failed ({response.status_code})")

        except Exception as e:
            self.search_failed.emit(str(e))


# ============================
# CAMERA WIDGET
# ============================
class CameraWidget(QWidget):
    capture_requested = pyqtSignal(np.ndarray)

    def __init__(self):
        super().__init__()
        self.camera = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.current_frame = None
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        self.label = QLabel("📷 Initializing camera...")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumSize(640, 480)
        self.label.setStyleSheet("background:#fff;border:2px solid #ddd;border-radius:10px;")
        layout.addWidget(self.label)

    def start_camera(self):
        for idx in [0, 1, 2]:
            cam = cv2.VideoCapture(idx)
            if cam.isOpened():
                self.camera = cam
                self.timer.start(30)
                return True
        self.label.setText("❌ Camera not available")
        return False

    def stop_camera(self):
        self.timer.stop()
        if self.camera:
            self.camera.release()
            self.camera = None

    def update_frame(self):
        if not self.camera:
            return
        ret, frame = self.camera.read()
        if not ret:
            return

        self.current_frame = frame
        self.display_frame(frame)

    def display_frame(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(img).scaled(
            self.label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.label.setPixmap(pix)


# ============================
# FACE SEARCH DIALOG
# ============================
class FaceSearchDialog(QDialog):
    search_completed = pyqtSignal(list)

    def __init__(self, face_detector, resnet, device, api_base, parent=None):
        super().__init__(parent)
        self.face_detector = face_detector
        self.resnet = resnet
        self.device = device
        self.api_base = api_base

        self.current_embedding = None
        self.settings = QSettings("FaceSync", "FaceSearch")

        self.setWindowTitle("Face Search")
        self.resize(1200, 750)

        # ✅ WORKER (START ONCE)
        self.detection_worker = FaceDetectionWorker(
            self.face_detector, self.resnet, self.device
        )
        self.detection_worker.face_detected.connect(self.on_face_detected)
        self.detection_worker.detection_failed.connect(self.on_detection_failed)
        

        self.init_ui()
        self.setup_animation()
        self.load_settings()

    # ============================
    # UI
    # ============================
    def init_ui(self):
        main = QVBoxLayout(self)

        title = QLabel("🔍 Face Search")
        title.setStyleSheet("font-size:24px;font-weight:bold;")
        main.addWidget(title)

        self.create_settings_panel()
        main.addWidget(self.settings_group)

        splitter = QSplitter(Qt.Horizontal)
        main.addWidget(splitter)

        # LEFT (CAMERA)
        left = QWidget()
        lyt = QVBoxLayout(left)

        self.camera_widget = CameraWidget()
        lyt.addWidget(self.camera_widget)

        self.search_btn = QPushButton("🔍 Search")
        self.search_btn.setEnabled(False)
        self.search_btn.clicked.connect(self.perform_search)
        lyt.addWidget(self.search_btn)

        self.status_label = QLabel("Position your face")
        lyt.addWidget(self.status_label)

        splitter.addWidget(left)

        # RIGHT (RESULTS)
        right = QWidget()
        rlyt = QVBoxLayout(right)

        self.results_list = QListWidget()
        rlyt.addWidget(self.results_list)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        rlyt.addWidget(self.progress)

        splitter.addWidget(right)

        # AUTO CAPTURE
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.auto_capture)

    def create_settings_panel(self):
        self.settings_group = QGroupBox("🔧 Search Settings")
        lyt = QHBoxLayout(self.settings_group)

        self.radius_slider = QSlider(Qt.Horizontal)
        self.radius_slider.setRange(70, 90)
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(70, 90)

        self.radius_slider.valueChanged.connect(self.radius_spin.setValue)
        self.radius_spin.valueChanged.connect(self.radius_slider.setValue)

        lyt.addWidget(QLabel("Similarity %"))
        lyt.addWidget(self.radius_slider)
        lyt.addWidget(self.radius_spin)

        self.auto_save = QCheckBox("Auto Save")
        self.auto_save.setChecked(True)
        lyt.addWidget(self.auto_save)

    # ============================
    # CAMERA FLOW
    # ============================
    

    def closeEvent(self, e):
        self.auto_timer.stop()
        self.camera_widget.stop_camera()
        self.detection_worker.stop()
        self.save_settings()
        super().closeEvent(e)

    def auto_capture(self):
        if self.camera_widget.current_frame is not None:
            self.detection_worker.enqueue_frame(
                self.camera_widget.current_frame
            )

    # ============================
    # FACE DETECTION CALLBACK
    # ============================
    def on_face_detected(self, frame, embedding):
        self.current_embedding = embedding
        self.camera_widget.display_frame(frame)
        self.search_btn.setEnabled(True)
        self.status_label.setText("✅ Face detected")

    def on_detection_failed(self, msg):
        self.search_btn.setEnabled(False)
        self.status_label.setText(f"⚠️ {msg}")

    # ============================
    # SEARCH
    # ============================
    def perform_search(self):
        if not self.current_embedding:
            return

        radius = self.radius_spin.value() / 100.0
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.results_list.clear()

        self.search_thread = SearchThread(
            self.current_embedding, self.api_base, radius
        )
        self.search_thread.results_ready.connect(self.on_search_results)
        self.search_thread.search_failed.connect(self.on_search_failed)
        self.search_thread.finished.connect(
            lambda: self.progress.setVisible(False)
        )
        self.search_thread.start()

    def on_search_results(self, results):
        formatted = []

        for r in results:
            filename = r.get("filename") or os.path.basename(
                r.get("original_path", "")
            )
            formatted.append({
                "file_path": r.get("file_path"),
                "filename": filename,
                "similarity": r.get("similarity", 0),
                "outlet_name": r.get("outlet_name"),
                "thumbnail_path": r.get("thumbnail_path"),
                "original_path": r.get("original_path"),
            })

            item = QListWidgetItem(
                f"{filename} - {r.get('similarity',0)*100:.1f}%"
            )
            self.results_list.addItem(item)

        self.search_completed.emit(formatted)

    def on_search_failed(self, msg):
        self.status_label.setText(f"❌ {msg}")

    # ============================
    # SETTINGS
    # ============================
    def load_settings(self):
        val = self.settings.value("radius", 70, type=int)
        self.radius_slider.setValue(val)
        self.radius_spin.setValue(val)

    def save_settings(self):
        if self.auto_save.isChecked():
            self.settings.setValue("radius", self.radius_spin.value())

    # ============================
    # ANIMATION
    # ============================
    def setup_animation(self):
        self.setWindowOpacity(0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(250)
        anim.setStartValue(0)
        anim.setEndValue(1)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()
        self._anim = anim

    def post_show_init(self):
        # start worker setelah dialog terlihat
        self.detection_worker.start()

        # start camera setelah event loop jalan
        QTimer.singleShot(100, self.start_camera_safe)
    
    def start_camera_safe(self):
        if self.camera_widget.start_camera():
            self.auto_timer.start(500)

