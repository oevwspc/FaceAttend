"""Yüz kaydı örneklerinin kalite denetimi."""

import cv2
import numpy as np

from app.core.config import get_settings
from app.face.engine import FaceAnalysis


class SampleRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def sharpness(image: np.ndarray, box: tuple[int, int, int, int]) -> float:
    """Yüz bölgesinde Laplace varyansı (düşük = bulanık)."""
    x, y, w, h = box
    region = image[y : y + h, x : x + w]
    if region.size == 0:
        return 0.0
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def check_sample(image: np.ndarray, faces: list[FaceAnalysis], existing: list[np.ndarray]) -> FaceAnalysis:
    settings = get_settings()
    if not faces:
        raise SampleRejected("no_face", "Görüntüde yüz bulunamadı.")
    if len(faces) > 1:
        raise SampleRejected("multiple_faces", "Görüntüde birden fazla yüz var; kayıt için tek kişi olmalı.")
    face = faces[0]
    if face.score < settings.face_detection_min_score:
        raise SampleRejected("low_detection_score", "Yüz algılama puanı düşük; daha net ve önden bir fotoğraf kullanın.")
    if min(face.box[2], face.box[3]) < settings.face_min_face_size:
        raise SampleRejected(
            "face_too_small", f"Yüz çok küçük (en az {settings.face_min_face_size} piksel olmalı); kameraya yaklaşın."
        )
    if sharpness(image, face.box) < settings.face_min_sharpness:
        raise SampleRejected("blurry", "Görüntü bulanık; sabit durup tekrar deneyin.")
    if existing:
        best = max(float(np.dot(face.embedding, sample)) for sample in existing)
        if best < settings.face_match_low_threshold:
            raise SampleRejected(
                "inconsistent_sample", "Örnek önceki örneklerle tutarsız; aynı kişiye ait olduğundan emin olun."
            )
    return face
