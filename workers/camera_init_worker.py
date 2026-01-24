# workers/camera_init_worker.py

import cv2
from PyQt5.QtCore import QThread, pyqtSignal


class CameraInitWorker(QThread):
    camera_ready = pyqtSignal(object)
    camera_failed = pyqtSignal(str)

    def __init__(self, camera_indices=(0, 1, 2), parent=None):
        super().__init__(parent)
        self.camera_indices = camera_indices
        self._running = True

    def run(self):
        for idx in self.camera_indices:
            if not self._running:
                return

            # 1️⃣ coba DSHOW (paling cepat di Windows)
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if cap.isOpened():
                self.camera_ready.emit(cap)
                return
            cap.release()

            # 2️⃣ fallback: backend default
            cap = cv2.VideoCapture(idx)
            if cap.isOpened():
                self.camera_ready.emit(cap)
                return
            cap.release()

        self.camera_failed.emit("No available camera found")

    def stop(self):
        self._running = False
        self.wait(1000)
