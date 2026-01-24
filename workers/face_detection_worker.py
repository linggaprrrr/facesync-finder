import time
import cv2
import numpy as np
import torch
from PyQt5.QtCore import QThread, pyqtSignal, QMutex, QWaitCondition

class FaceDetectionWorker(QThread):
    face_detected = pyqtSignal(np.ndarray, list)
    detection_failed = pyqtSignal(str)

    def __init__(self, face_detector, resnet, device, parent=None):
        super().__init__(parent)
        self.face_detector = face_detector
        self.resnet = resnet
        self.device = device

        self._running = True
        self._frame = None
        self._mutex = QMutex()
        self._has_frame = QWaitCondition()

        self._last_infer_time = 0
        self.infer_interval = 1.0  # 🔒 throttle (seconds)

    # =====================
    # PUBLIC API
    # =====================
    def enqueue_frame(self, frame: np.ndarray):
        """Dipanggil dari UI thread"""
        self._mutex.lock()
        self._frame = frame.copy()   # drop frame lama (latest only)
        self._has_frame.wakeOne()
        self._mutex.unlock()

    def stop(self):
        self._running = False
        self._has_frame.wakeOne()
        self.wait(2000)

    # =====================
    # THREAD LOOP
    # =====================
    def run(self):
        while self._running:
            self._mutex.lock()
            if self._frame is None:
                self._has_frame.wait(self._mutex)

            frame = self._frame
            self._frame = None
            self._mutex.unlock()

            if frame is None:
                continue

            # ⏱️ throttle inference
            now = time.time()
            if now - self._last_infer_time < self.infer_interval:
                continue
            self._last_infer_time = now

            self._process_frame(frame)

    # =====================
    # CORE LOGIC
    # =====================
    def _process_frame(self, frame):
        try:
            success, faces = self.face_detector.detect(frame)
            if not success or not faces:
                self.detection_failed.emit("No face detected")
                return

            # Ambil face terbesar
            x, y, w, h = map(int, max(faces, key=lambda f: f[2] * f[3])[:4])
            face_crop = frame[y:y+h, x:x+w]

            if face_crop.size == 0:
                return

            # Preprocess
            face_rgb = cv2.cvtColor(face_crop, cv2.COLOR_BGR2RGB)
            face_resized = cv2.resize(face_rgb, (160, 160))
            tensor = torch.from_numpy(face_resized).permute(2, 0, 1).float()
            tensor = (tensor / 255.0 - 0.5) / 0.5
            tensor = tensor.unsqueeze(0).to(self.device)

            with torch.no_grad():
                embedding = (
                    self.resnet(tensor)
                    .squeeze()
                    .cpu()
                    .numpy()
                    .tolist()
                )

            # Draw overlay
            preview = frame.copy()
            cv2.rectangle(preview, (x, y), (x+w, y+h), (0, 255, 0), 2)

            self.face_detected.emit(preview, embedding)

        except Exception as e:
            self.detection_failed.emit(str(e))
