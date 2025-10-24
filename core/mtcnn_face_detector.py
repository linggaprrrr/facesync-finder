import time
import logging
import cv2
import numpy as np
import torch
from facenet_pytorch import MTCNN

logger = logging.getLogger(__name__)

class OptimizedMTCNNDetector:
    """Optimized MTCNN detector"""

    def __init__(self, device='cpu', image_size=160, min_face_size=20, thresholds=[0.7, 0.8, 0.8], max_size=640):
        self.device = torch.device(device)
        self.image_size = image_size
        self.min_face_size = min_face_size
        self.thresholds = thresholds
        self.max_size = max_size
        
        self.mtcnn = MTCNN(
            image_size=self.image_size,
            margin=10,
            min_face_size=self.min_face_size,
            thresholds=self.thresholds,
            factor=0.709,
            post_process=True,
            keep_all=True,
            device=self.device
        )

        self.model_warmed = False
        self._warm_up_model()

    def _warm_up_model(self):
        """Warm up MTCNN dengan dummy image"""
        try:
            dummy_img = np.ones((224, 224, 3), dtype=np.uint8) * 128
            self.mtcnn.detect(dummy_img)
            self.model_warmed = True
            logger.info("✅ MTCNN model warmed up")
        except Exception as e:
            logger.warning(f"⚠️ Model warm up failed: {e}")

    def detect_with_resize(self, img):
        """Detect wajah dengan resizing jika terlalu besar"""
        original_h, original_w = img.shape[:2]

        if max(original_w, original_h) > self.max_size:
            scale = self.max_size / max(original_w, original_h)
            new_w = int(original_w * scale)
            new_h = int(original_h * scale)
            resized_img = cv2.resize(img, (new_w, new_h))
            logger.debug(f"🔄 Resized {original_w}x{original_h} → {new_w}x{new_h}")

            boxes, probs = self.mtcnn.detect(resized_img)
            if boxes is None:
                return None, None

            # Scale kembali ke ukuran asli
            boxes /= scale
        else:
            boxes, probs = self.mtcnn.detect(img)

        return boxes, probs

    def detect(self, img):
        """Main detection method: return list of [x, y, w, h, confidence]"""
        try:
            start_time = time.time()
            boxes, probs = self.detect_with_resize(img)
            detection_time = time.time() - start_time
            logger.info(f"🔍 Detection time: {detection_time:.3f}s")

            if boxes is None or probs is None:
                return False, None

            faces_list = []
            img_h, img_w = img.shape[:2]

            for (box, conf) in zip(boxes, probs):
                x1, y1, x2, y2 = box
                x, y, w, h = int(x1), int(y1), int(x2 - x1), int(y2 - y1)
                conf = float(conf)

                # Validasi bbox
                if w <= 0 or h <= 0:
                    logger.warning(f"⚠️ Invalid bbox: {box}")
                    continue

                # Clamp agar tidak keluar frame
                x = max(0, min(x, img_w - 1))
                y = max(0, min(y, img_h - 1))
                w = max(1, min(w, img_w - x))
                h = max(1, min(h, img_h - y))

                faces_list.append([x, y, w, h, conf])
                logger.debug(f"Face bbox: x={x}, y={y}, w={w}, h={h}, conf={conf:.3f}")

            return True, faces_list

        except Exception as e:
            logger.error(f"❌ Error dalam deteksi: {e}")
            return False, None
