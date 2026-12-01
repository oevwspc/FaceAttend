import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.face.engine import FaceAnalysis, FaceEngineUnavailable, OpenCVFaceEngine, face_engine_status
from app.face.image import decode_frame
from app.face.models import SFACE_FILE, YUNET_FILE, verify_model_files
from tests.face_fakes import FakeFaceEngine, make_frame, unit_vector

MODELS_DIR = Path("models")
requires_models = pytest.mark.skipif(
    not ((MODELS_DIR / YUNET_FILE).exists() and (MODELS_DIR / SFACE_FILE).exists()),
    reason="models/ içinde YuNet/SFace dosyaları yok",
)


def test_missing_model_files_make_engine_unavailable(tmp_path):
    with pytest.raises(FaceEngineUnavailable):
        OpenCVFaceEngine(tmp_path, pool_size=1)


def test_wrong_hash_is_rejected(tmp_path):
    (tmp_path / YUNET_FILE).write_bytes(b"x")
    (tmp_path / SFACE_FILE).write_bytes(b"y")
    with pytest.raises(FaceEngineUnavailable):
        verify_model_files(tmp_path)


def test_status_unavailable_when_models_missing(tmp_path, monkeypatch):
    from app.face import engine as engine_module

    monkeypatch.setattr(engine_module, "_models_dir", lambda: tmp_path)
    monkeypatch.setattr(engine_module, "_engine", None)
    assert face_engine_status() == "unavailable"


def test_health_reports_face_status(client):
    body = client.get("/api/v1/health").json()
    assert body["face_recognition"] in {"ready", "not_loaded", "unavailable"}


def test_fake_engine_returns_scripted_faces():
    fake = FakeFaceEngine()
    fake.script(5, [FaceAnalysis((10, 10, 100, 100), 0.95, unit_vector(0))])
    assert fake.analyze(decode_frame(make_frame(5)))[0].score == 0.95
    assert fake.analyze(decode_frame(make_frame(6))) == []


@pytest.mark.real_models
@requires_models
def test_real_models_verify_and_status():
    verify_model_files(MODELS_DIR)


@pytest.mark.real_models
@requires_models
def test_real_engine_finds_no_face_in_noise():
    engine = OpenCVFaceEngine(MODELS_DIR, pool_size=1)
    assert engine.analyze(decode_frame(make_frame(1))) == []


@pytest.mark.real_models
@requires_models
def test_real_engine_handles_concurrent_calls():
    from concurrent.futures import ThreadPoolExecutor

    engine = OpenCVFaceEngine(MODELS_DIR, pool_size=2)
    frame = decode_frame(make_frame(1, size=(640, 480)))
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(engine.analyze, [frame] * 8))
    assert results == [[]] * 8


def _local_face_images() -> list[Path]:
    folder = os.environ.get("FACEATTEND_TEST_FACES_DIR")
    if not folder:
        return []
    return sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"})


@pytest.mark.real_models
@requires_models
@pytest.mark.skipif(not _local_face_images(), reason="FACEATTEND_TEST_FACES_DIR ile yerel yüz klasörü verilmedi")
def test_real_engine_embeds_local_face():
    engine = OpenCVFaceEngine(MODELS_DIR, pool_size=1)
    image = cv2.imread(str(_local_face_images()[0]))
    faces = engine.analyze(image)
    assert faces, "yerel görüntüde yüz bulunamadı"
    assert faces[0].embedding.shape == (128,)
    assert np.linalg.norm(faces[0].embedding) == pytest.approx(1.0, abs=1e-3)
