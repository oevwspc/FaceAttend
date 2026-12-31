import json
import os
import threading

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.face.crypto import EmbeddingCipher
from app.database.connection import SessionLocal
from app.face.engine import FaceAnalysis
from app.models import AuditLog, FaceEnrollment, Student
from tests.face_fakes import make_frame, unit_vector, vector_with_similarity
from tests.recognition_helpers import wait_until_blocked

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
BASE = unit_vector(0)
GOOD_BOX = (60, 40, 150, 150)
URL = "/api/v1/face-enrollments/students/{}"


@pytest.fixture
def student(db):
    student = Student(full_name="Deneme Öğrenci", student_number="F001")
    db.add(student)
    db.commit()
    return student


@pytest.fixture
def scripted(fake_engine):
    """token -> senaryo: 1..10 tutarlı iyi örnekler, 20+ hatalı örnekler."""
    for i in range(1, 11):
        fake_engine.script(i, [FaceAnalysis(GOOD_BOX, 0.95, vector_with_similarity(BASE, 0.9, 10 + i))])
    fake_engine.script(20, [])  # yüz yok
    fake_engine.script(21, [FaceAnalysis(GOOD_BOX, 0.95, BASE), FaceAnalysis((200, 40, 100, 100), 0.95, BASE)])
    fake_engine.script(22, [FaceAnalysis(GOOD_BOX, 0.80, BASE)])  # düşük algılama puanı
    fake_engine.script(23, [FaceAnalysis((60, 40, 60, 60), 0.95, BASE)])  # küçük yüz
    fake_engine.script(24, [FaceAnalysis(GOOD_BOX, 0.95, unit_vector(50))])  # başka biri
    return fake_engine


def upload(client, headers, student_id, token, flat=False):
    return post_raw(client, headers, student_id, make_frame(token, flat=flat))


def post_raw(client, headers, student_id, body, content_type="image/png"):
    return client.post(
        URL.format(student_id) + "/samples", content=body, headers={**headers, "Content-Type": content_type}
    )


def create(client, headers, student_id):
    return client.post(URL.format(student_id), json={"consent_confirmed": True}, headers=headers)


def assert_no_biometrics(body):
    text = json.dumps(body)
    assert "encrypted" not in text
    assert '"embedding"' not in text
    assert '"samples"' not in text


def test_create_requires_consent(client, admin_headers, student):
    assert client.post(URL.format(student.id), json={}, headers=admin_headers).status_code == 422
    response = client.post(URL.format(student.id), json={"consent_confirmed": False}, headers=admin_headers)
    assert response.status_code == 422


def test_full_lifecycle(client, admin_headers, student, scripted, db):
    created = create(client, admin_headers, student.id)
    assert created.status_code == 201, created.text
    assert created.json()["enrollment_status"] == "pending"
    assert created.json()["consent_given_at"] is not None
    for token in (1, 2, 3):
        response = upload(client, admin_headers, student.id, token)
        assert response.status_code == 200, response.text
        assert_no_biometrics(response.json())
    activated = client.post(URL.format(student.id) + "/activate", headers=admin_headers)
    assert activated.status_code == 200, activated.text
    body = client.get(URL.format(student.id), headers=admin_headers).json()
    assert body["enrollment_status"] == "active" and body["sample_count"] == 3
    assert body["embedding_model"] == "fake_sface"
    assert_no_biometrics(body)
    listing = client.get("/api/v1/face-enrollments", headers=admin_headers)
    assert listing.status_code == 200 and listing.json()[0]["student_id"] == student.id
    assert_no_biometrics(listing.json())
    stored = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id))
    db.refresh(stored)
    vectors = EmbeddingCipher(os.environ["FACE_ENCRYPTION_KEY"]).decrypt(stored.encrypted_face_representation)
    assert len(vectors) == 3


def test_create_twice_conflicts(client, admin_headers, student):
    assert create(client, admin_headers, student.id).status_code == 201
    assert create(client, admin_headers, student.id).status_code == 409


def test_concurrent_create_conflicts(client, admin_headers, student, db):
    """İki istek aynı anda 'kayıt yok' görürse ikincisi 500 değil 409 almalı."""
    student_id = student.id
    with SessionLocal() as first:
        first.add(FaceEnrollment(student_id=student_id))
        first.flush()  # henüz commit edilmedi: ikinci istek bu kaydı göremez, eklerken bekler
        result = {}
        thread = threading.Thread(target=lambda: result.update(r=create(client, admin_headers, student_id)))
        thread.start()
        assert wait_until_blocked(thread), "ikinci istek ilkini beklemedi"
        first.commit()
    thread.join(timeout=30)
    assert result["r"].status_code == 409, result["r"].text
    assert len(db.scalars(select(FaceEnrollment)).all()) == 1


def test_unknown_student_404(client, admin_headers):
    assert create(client, admin_headers, 9999).status_code == 404
    assert client.get(URL.format(9999), headers=admin_headers).status_code == 404


def test_activate_needs_min_samples(client, admin_headers, student, scripted):
    create(client, admin_headers, student.id)
    upload(client, admin_headers, student.id, 1)
    upload(client, admin_headers, student.id, 2)
    assert client.post(URL.format(student.id) + "/activate", headers=admin_headers).status_code == 409


@pytest.mark.parametrize(
    ("token", "flat", "needle"),
    [
        (20, False, "yüz bulunamadı"),
        (21, False, "birden fazla"),
        (22, False, "algılama"),
        (23, False, "küçük"),
        (1, True, "bulanık"),
    ],
)
def test_sample_quality_errors(client, admin_headers, student, scripted, token, flat, needle):
    create(client, admin_headers, student.id)
    response = upload(client, admin_headers, student.id, token, flat=flat)
    assert response.status_code == 422
    assert needle in response.json()["detail"].lower()


def test_inconsistent_sample_rejected(client, admin_headers, student, scripted):
    create(client, admin_headers, student.id)
    assert upload(client, admin_headers, student.id, 1).status_code == 200
    response = upload(client, admin_headers, student.id, 24)
    assert response.status_code == 422 and "tutarsız" in response.json()["detail"].lower()


def test_invalid_image_rejected(client, admin_headers, student, scripted):
    create(client, admin_headers, student.id)
    response = post_raw(client, admin_headers, student.id, PNG_SIGNATURE + b"\x00" * 50)
    assert response.status_code == 422


def test_sample_limit(client, admin_headers, student, scripted):
    create(client, admin_headers, student.id)
    for token in range(1, 11):
        assert upload(client, admin_headers, student.id, token).status_code == 200
    response = upload(client, admin_headers, student.id, 1)
    assert response.status_code == 422 and "en fazla" in response.json()["detail"].lower()


def test_samples_only_while_pending(client, admin_headers, student, scripted):
    create(client, admin_headers, student.id)
    for token in (1, 2, 3):
        upload(client, admin_headers, student.id, token)
    client.post(URL.format(student.id) + "/activate", headers=admin_headers)
    assert upload(client, admin_headers, student.id, 4).status_code == 409


def test_revoke_clears_representation(client, admin_headers, student, scripted, db):
    create(client, admin_headers, student.id)
    upload(client, admin_headers, student.id, 1)
    response = client.post(URL.format(student.id) + "/revoke", headers=admin_headers)
    assert response.status_code == 200 and response.json()["enrollment_status"] == "revoked"
    stored = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id))
    db.refresh(stored)
    assert stored.encrypted_face_representation is None and stored.sample_count == 0
    assert client.post(URL.format(student.id) + "/activate", headers=admin_headers).status_code == 409


def test_delete_removes_row(client, admin_headers, student, scripted, db):
    create(client, admin_headers, student.id)
    upload(client, admin_headers, student.id, 1)
    assert client.delete(URL.format(student.id), headers=admin_headers).status_code == 204
    assert db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id)) is None
    descriptions = " ".join(db.scalars(select(AuditLog.description)).all())
    assert "silindi" in descriptions
    assert client.get(URL.format(student.id), headers=admin_headers).status_code == 404
    assert create(client, admin_headers, student.id).status_code == 201  # yeniden başlatılabilir


@pytest.mark.security
def test_permissions(client, admin_headers, make_teacher, make_student_account, scripted):
    _, teacher_headers = make_teacher("hoca2")
    own, own_headers = make_student_account("ogr1", "S100")
    other, _ = make_student_account("ogr2", "S200")
    assert create(client, teacher_headers, own.id).status_code == 403
    assert create(client, own_headers, own.id).status_code == 403
    assert create(client, admin_headers, own.id).status_code == 201
    assert create(client, admin_headers, other.id).status_code == 201
    assert upload(client, teacher_headers, own.id, 1).status_code == 403
    assert client.get(URL.format(own.id), headers=own_headers).status_code == 200
    assert client.get(URL.format(other.id), headers=own_headers).status_code == 403
    assert client.get(URL.format(own.id), headers=teacher_headers).status_code == 403
    assert client.get("/api/v1/face-enrollments", headers=own_headers).status_code == 403
    assert client.delete(URL.format(own.id), headers=teacher_headers).status_code == 403


def test_engine_unavailable_returns_503(client, admin_headers, student, monkeypatch, tmp_path):
    from app.face import engine as engine_module

    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(engine_module, "_models_dir", lambda: tmp_path)
    create(client, admin_headers, student.id)
    assert upload(client, admin_headers, student.id, 1).status_code == 503


def test_missing_key_returns_503(client, admin_headers, student, scripted, monkeypatch):
    from app.face import crypto

    def unavailable():
        raise crypto.FaceCryptoUnavailable

    monkeypatch.setattr(crypto, "get_cipher", unavailable)
    create(client, admin_headers, student.id)
    assert upload(client, admin_headers, student.id, 1).status_code == 503


@pytest.mark.security
def test_sample_with_rotated_key_returns_409(client, admin_headers, student, scripted, db):
    create(client, admin_headers, student.id)
    stored = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id))
    stored.encrypted_face_representation = EmbeddingCipher(Fernet.generate_key().decode()).encrypt([BASE], "x")
    stored.sample_count = 1
    db.commit()
    response = upload(client, admin_headers, student.id, 1)
    assert response.status_code == 409
    assert "çözülemedi" in response.json()["detail"]


@pytest.mark.security
def test_no_image_written_to_disk(client, admin_headers, student, scripted, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    create(client, admin_headers, student.id)
    assert upload(client, admin_headers, student.id, 1).status_code == 200
    assert list(tmp_path.rglob("*")) == []


@pytest.fixture
def no_spooling(monkeypatch):
    """İnceleme bulgusu C1: multipart yüklemeler 1 MB'tan sonra geçici dosyaya yazılıyordu."""
    import tempfile

    def fail(*args, **kwargs):
        raise AssertionError("yükleme diske taşındı (SpooledTemporaryFile.rollover)")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail)


@pytest.mark.security
def test_large_valid_upload_is_never_spooled_to_disk(client, admin_headers, student, scripted, no_spooling):
    create(client, admin_headers, student.id)
    body = make_frame(1, size=(900, 560))
    assert 1_048_576 < len(body) < 2_097_152
    assert post_raw(client, admin_headers, student.id, body).status_code == 200


@pytest.mark.security
def test_unauthenticated_upload_rejected(client, student, no_spooling):
    response = post_raw(client, {}, student.id, PNG_SIGNATURE + bytes(5_000_000))
    assert response.status_code == 401


@pytest.mark.security
def test_oversized_upload_rejected_413(client, admin_headers, student, scripted, no_spooling):
    create(client, admin_headers, student.id)
    assert post_raw(client, admin_headers, student.id, PNG_SIGNATURE + bytes(3_000_000)).status_code == 413


@pytest.mark.security
def test_multipart_or_other_content_type_rejected_415(client, admin_headers, student, scripted, no_spooling):
    create(client, admin_headers, student.id)
    files = {"file": ("a.png", make_frame(1), "image/png")}
    assert client.post(URL.format(student.id) + "/samples", files=files, headers=admin_headers).status_code == 415
    assert post_raw(client, admin_headers, student.id, make_frame(1), "text/plain").status_code == 415


def _upload_while_gated(client, headers, student_id, engine, during):
    """Örnek yükleme analiz aşamasında bekletilir, bu sırada `during()` çalışır, sonra yükleme bırakılır."""
    import threading

    engine.gate = threading.Event()
    result = {}
    thread = threading.Thread(target=lambda: result.update(r=upload(client, headers, student_id, 1)))
    thread.start()
    for _ in range(100):
        if engine.calls:
            break
        threading.Event().wait(0.05)
    during()
    engine.gate.set()
    thread.join(timeout=30)
    engine.gate = None
    return result["r"]


@pytest.mark.security
def test_sample_upload_racing_revoke_leaves_no_vectors(client, admin_headers, student, scripted, db):
    """M3: iptal ile eşzamanlı örnek yükleme, iptal edilmiş kayda yüz verisi yazmamalı."""
    create(client, admin_headers, student.id)
    response = _upload_while_gated(
        client, admin_headers, student.id, scripted,
        lambda: client.post(URL.format(student.id) + "/revoke", headers=admin_headers),
    )
    assert response.status_code == 409
    stored = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id))
    db.refresh(stored)
    assert stored.enrollment_status == "revoked"
    assert stored.encrypted_face_representation is None and stored.sample_count == 0


@pytest.mark.security
def test_sample_upload_racing_delete_does_not_500(client, admin_headers, student, scripted, db):
    create(client, admin_headers, student.id)
    response = _upload_while_gated(
        client, admin_headers, student.id, scripted,
        lambda: client.delete(URL.format(student.id), headers=admin_headers),
    )
    assert response.status_code in (404, 409)
    assert db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id)) is None


@pytest.mark.security
def test_revoke_with_stale_view_still_clears_vectors(client, admin_headers, student, scripted, db):
    """M3 (ters sıra): iptal işlemi kaydı örnek eklenmeden önce okumuş olsa bile yüz verisi silinmeli."""
    from app.database.connection import SessionLocal
    from app.models import User
    from app.services import enrollment_service

    create(client, admin_headers, student.id)
    with SessionLocal() as revoking:
        stale = enrollment_service.get_enrollment(revoking, student.id)  # örnek yokken okundu
        assert stale.encrypted_face_representation is None
        assert upload(client, admin_headers, student.id, 1).status_code == 200  # başka işlem örnek ekledi
        admin = revoking.scalar(select(User).where(User.username == "admin"))
        enrollment_service.revoke(revoking, stale, admin)
    stored = db.scalar(select(FaceEnrollment).where(FaceEnrollment.student_id == student.id))
    db.refresh(stored)
    assert stored.enrollment_status == "revoked"
    assert stored.encrypted_face_representation is None and stored.sample_count == 0
