"""YuNet (algılama) + SFace (özellik çıkarma) yüz motoru.

Modeller süreç başına bir kez, ilk kullanımda yüklenir. OpenCV'nin FaceDetectorYN / FaceRecognizerSF
nesneleri iş parçacığı güvenli kabul edilmediğinden N adet model çifti bir havuzda tutulur; her çağrı
bir çift ödünç alır. Görüntüler ve vektörler loglanmaz.
"""

import logging
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.core.config import get_settings
from app.face.models import SFACE_FILE, YUNET_FILE, model_files_present, verify_model_files

logger = logging.getLogger("faceattend.face")

# Canlı tanımada en düşük algılama puanı; kayıt örnekleri için ayrıca FACE_DETECTION_MIN_SCORE uygulanır.
DETECTION_SCORE_THRESHOLD = 0.6
NMS_THRESHOLD = 0.3
TOP_K = 50


class FaceEngineUnavailable(Exception):
    def __init__(self, message: str = "Yüz tanıma motoru kullanılamıyor."):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class FaceAnalysis:
    box: tuple[int, int, int, int]  # x, y, genişlik, yükseklik (piksel)
    score: float  # YuNet algılama puanı
    embedding: np.ndarray  # SFace özellik vektörü, float32 (128,), L2-normalize


class FaceEngine(Protocol):
    model_name: str

    def analyze(self, image: np.ndarray) -> list[FaceAnalysis]: ...


class OpenCVFaceEngine:
    model_name = "sface_2021dec"

    def __init__(self, models_dir: Path, pool_size: int):
        verify_model_files(models_dir)
        self._pool: queue.Queue = queue.Queue()
        try:
            for _ in range(pool_size):
                detector = cv2.FaceDetectorYN.create(
                    str(models_dir / YUNET_FILE), "", (320, 320), DETECTION_SCORE_THRESHOLD, NMS_THRESHOLD, TOP_K
                )
                recognizer = cv2.FaceRecognizerSF.create(str(models_dir / SFACE_FILE), "")
                self._pool.put((detector, recognizer))
        except cv2.error:
            logger.exception("Yüz modelleri yüklenemedi")
            raise FaceEngineUnavailable("Yüz modelleri yüklenemedi.") from None

    def analyze(self, image: np.ndarray) -> list[FaceAnalysis]:
        height, width = image.shape[:2]
        detector, recognizer = self._pool.get()
        try:
            detector.setInputSize((width, height))
            _, faces = detector.detect(image)
            results: list[FaceAnalysis] = []
            if faces is None:
                return results
            for row in faces:
                aligned = recognizer.alignCrop(image, row)
                feature = recognizer.feature(aligned).astype(np.float32).ravel()
                norm = float(np.linalg.norm(feature))
                if norm == 0.0:
                    continue
                results.append(FaceAnalysis(_clip_box(row[:4], width, height), float(row[14]), feature / norm))
            return results
        finally:
            self._pool.put((detector, recognizer))


def _clip_box(raw: np.ndarray, width: int, height: int) -> tuple[int, int, int, int]:
    x, y, w, h = (round(float(v)) for v in raw)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(width, x + w), min(height, y + h)
    return x0, y0, max(0, x1 - x0), max(0, y1 - y0)


_engine: FaceEngine | None = None
_override: FaceEngine | None = None
_lock = threading.Lock()


def _models_dir() -> Path:
    return Path(get_settings().face_models_dir)


def override_face_engine(engine: FaceEngine | None) -> None:
    """Testler için: verilen motoru kullan (None: geri al)."""
    global _override
    _override = engine


def get_face_engine() -> FaceEngine:
    global _engine
    if _override is not None:
        return _override
    if _engine is None:
        with _lock:
            if _engine is None:
                started = time.perf_counter()
                _engine = OpenCVFaceEngine(_models_dir(), get_settings().face_max_concurrent_inferences)
                logger.info("Yüz modelleri yüklendi (%.0f ms)", (time.perf_counter() - started) * 1000)
    return _engine


def face_engine_status() -> str:
    """Modeli yüklemeden durum bildirir: ready | not_loaded | unavailable."""
    if _override is not None or _engine is not None:
        return "ready"
    if not model_files_present(_models_dir()) or not get_settings().face_encryption_key:
        return "unavailable"
    return "not_loaded"
