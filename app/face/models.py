"""Model dosyaları ve bütünlük denetimi.

Kaynak: github.com/opencv/opencv_zoo (main). SHA256 değerleri depodaki Git LFS işaretçilerinden alınmıştır.
- YuNet (yüz algılama): MIT lisansı, Copyright (c) 2020 Shiqi Yu.
- SFace (yüz tanıma): Apache-2.0.
"""

import hashlib
from pathlib import Path

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"

MODEL_SHA256: dict[str, str] = {
    YUNET_FILE: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    SFACE_FILE: "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model_files_present(models_dir: Path) -> bool:
    return all((models_dir / name).is_file() for name in MODEL_SHA256)


def verify_model_files(models_dir: Path) -> None:
    """Dosyalar yoksa veya SHA256 tutmazsa FaceEngineUnavailable fırlatır."""
    from app.face.engine import FaceEngineUnavailable

    for name, expected in MODEL_SHA256.items():
        path = models_dir / name
        if not path.is_file():
            raise FaceEngineUnavailable(
                f"Model dosyası bulunamadı: {name}. 'python scripts/download_models.py' ile indirin."
            )
        if _sha256(path) != expected:
            raise FaceEngineUnavailable(f"Model dosyası doğrulanamadı (SHA256 uyuşmuyor): {name}.")
