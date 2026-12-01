import logging
import threading
from contextlib import contextmanager

import pytest
from sqlalchemy import func, select, update
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.face.engine import FaceAnalysis
from app.models import AttendanceRecord, Course, RecognitionCandidate, Teacher, User
from app.models.enums import AttendanceSessionStatus
from tests.face_fakes import make_frame, unit_vector, vector_with_similarity
from tests.recognition_helpers import active_session, enroll, student_vector
from tests.test_attendance import setup  # noqa: F401  (fixture)

pytestmark = pytest.mark.websocket

WS_URL = "/api/v1/attendance/sessions/{}/recognize"
BOX = (40, 30, 120, 120)


def token_of(headers: dict) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


@pytest.fixture
def fast_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "face_ws_min_frame_interval_ms", 0)
    monkeypatch.setattr(settings, "face_ws_auth_timeout_seconds", 2.0)
    return settings


@pytest.fixture
def ctx(db, setup, fake_engine, fast_settings):  # noqa: F811
    ids = [s["id"] for s in setup["students"]]
    for i, sid in enumerate(ids):
        enroll(db, sid, [student_vector(i)])
    fake_engine.script(1, [FaceAnalysis(BOX, 0.95, student_vector(0))])  # yüksek puan: öğrenci 0
    fake_engine.script(2, [FaceAnalysis(BOX, 0.93, vector_with_similarity(student_vector(1), 0.42, 100))])
    fake_engine.script(3, [FaceAnalysis(BOX, 0.91, unit_vector(120))])  # bilinmeyen
    fake_engine.script(4, [
        FaceAnalysis((10, 10, 100, 100), 0.95, student_vector(2)),
        FaceAnalysis((150, 10, 100, 100), 0.92, vector_with_similarity(student_vector(1), 0.42, 101)),
        FaceAnalysis((10, 120, 100, 100), 0.90, unit_vector(121)),
    ])
    session = active_session(db, setup)
    return {"ids": ids, "session": session, "token": token_of(setup["teacher_headers"]), "setup": setup,
            "engine": fake_engine}


def connect(client, ctx, session_id=None):
    return client.websocket_connect(WS_URL.format(session_id or ctx["session"].id))




def expect_close(ws, code: int):
    with pytest.raises(WebSocketDisconnect) as error:
        ws.receive_json()
    assert error.value.code == code


def records(db) -> int:
    return db.scalar(select(func.count()).select_from(AttendanceRecord))


# --- Kimlik doğrulama ve yetki ------------------------------------------------------


@pytest.mark.security
def test_auth_timeout_closes_4401(client, ctx, monkeypatch):
    monkeypatch.setattr(get_settings(), "face_ws_auth_timeout_seconds", 0.2)
    with connect(client, ctx) as ws:
        message = ws.receive_json()
        assert message["type"] == "error" and message["code"] == "unauthorized"
        expect_close(ws, 4401)


@pytest.mark.security
def test_invalid_token_closes_4401(client, ctx):
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": "gecersiz"})
        assert ws.receive_json()["code"] == "unauthorized"
        expect_close(ws, 4401)


@pytest.mark.security
def test_non_json_auth_message_is_error(client, ctx):
    with connect(client, ctx) as ws:
        ws.send_text("merhaba")
        assert ws.receive_json()["type"] == "error"
        expect_close(ws, 4401)


@pytest.mark.security
def test_binary_before_auth_is_error(client, ctx):
    with connect(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["type"] == "error"
        expect_close(ws, 4401)


@pytest.mark.security
def test_other_teacher_closes_4403(client, ctx, make_teacher):
    _, headers = make_teacher("baskahoca")
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": token_of(headers)})
        assert ws.receive_json()["code"] == "forbidden"
        expect_close(ws, 4403)


@pytest.mark.security
def test_student_closes_4403(client, ctx, make_student_account):
    _, headers = make_student_account("ogrenciws", "W1")
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": token_of(headers)})
        assert ws.receive_json()["code"] == "forbidden"
        expect_close(ws, 4403)


def test_unknown_session_closes_4404(client, ctx):
    with connect(client, ctx, session_id=99999) as ws:
        ws.send_json({"type": "auth", "token": ctx["token"]})
        assert ws.receive_json()["code"] == "not_found"
        expect_close(ws, 4404)


def test_planned_session_sends_session_closed_4409(client, db, ctx):
    db.execute(update(type(ctx["session"])).values(status=AttendanceSessionStatus.PLANNED))
    db.commit()
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": ctx["token"]})
        assert ws.receive_json()["type"] == "session_closed"
        expect_close(ws, 4409)


def test_engine_unavailable_closes_4503(client, ctx, monkeypatch, tmp_path):
    from app.face import engine as engine_module

    monkeypatch.setattr(engine_module, "_override", None)
    monkeypatch.setattr(engine_module, "_engine", None)
    monkeypatch.setattr(engine_module, "_models_dir", lambda: tmp_path)
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": ctx["token"]})
        message = ws.receive_json()
        assert message["type"] == "error" and message["code"] == "engine_unavailable"
        expect_close(ws, 4503)


# --- Sonuç türleri ------------------------------------------------------------------


def test_ready_message(client, ctx):
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": ctx["token"]})
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["session_id"] == ctx["session"].id
        assert ready["candidate_count"] == 3
        assert {"max_frame_bytes", "max_width", "max_height", "min_frame_interval_ms"} <= set(ready["limits"])


@contextmanager
def ready_ws(client, ctx):
    with connect(client, ctx) as ws:
        ws.send_json({"type": "auth", "token": ctx["token"]})
        assert ws.receive_json()["type"] == "ready"
        yield ws


def test_recognized_and_recorded(client, db, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        message = ws.receive_json()
    assert message["type"] == "frame_result" and message["frame_id"] == 1 and "processing_ms" in message
    [face] = message["faces"]
    assert face["result"] == "recognized_and_recorded"
    assert face["student"]["student_number"] == "N0" and face["attendance_status"] == "present"
    assert face["box"] == list(BOX)
    assert db.get(AttendanceRecord, face["record_id"]) is not None


def test_duplicate_attendance(client, db, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        first = ws.receive_json()["faces"][0]
        ws.send_bytes(make_frame(1))
        second = ws.receive_json()
    assert second["frame_id"] == 2
    assert second["faces"][0]["result"] == "duplicate_attendance"
    assert second["faces"][0]["record_id"] == first["record_id"]
    assert records(db) == 1


def test_pending_review(client, db, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(2))
        face = ws.receive_json()["faces"][0]
    assert face["result"] == "pending_review" and face["candidate_id"]
    assert db.get(RecognitionCandidate, face["candidate_id"]).status == "pending"
    assert records(db) == 0


@pytest.mark.security
def test_unknown_face_has_no_identity(client, db, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(3))
        face = ws.receive_json()["faces"][0]
    assert face == {"result": "unknown_face", "box": list(BOX), "detection_score": 0.91}
    assert records(db) == 0


def test_no_face_detected(client, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(5))
        message = ws.receive_json()
    assert message["type"] == "no_face_detected" and message["frame_id"] == 1 and "processing_ms" in message


def test_multiple_faces_in_one_frame(client, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(4))
        faces = ws.receive_json()["faces"]
    assert [f["result"] for f in faces] == ["recognized_and_recorded", "pending_review", "unknown_face"]


@pytest.mark.security
def test_invalid_frame_keeps_connection(client, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        bad = ws.receive_json()
        assert bad["type"] == "invalid_frame" and bad["code"] == "decode_failed" and bad["message"]
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["type"] == "frame_result"


@pytest.mark.security
def test_oversized_and_bomb_frames(client, ctx):
    from tests.face_fakes import png_header_only

    with ready_ws(client, ctx) as ws:
        ws.send_bytes(png_header_only(30000, 30000))
        assert ws.receive_json()["code"] == "too_large"
        ws.send_bytes(b"\xff\xd8\xff" + b"\x00" * (get_settings().face_max_frame_bytes + 1))
        assert ws.receive_json()["code"] == "too_large"


def test_processing_busy(client, ctx):
    gate = threading.Event()
    ctx["engine"].gate = gate
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        ws.send_bytes(make_frame(1))
        busy = ws.receive_json()
        assert busy["type"] == "processing_busy" and busy["message"]
        gate.set()
        result = ws.receive_json()
        assert result["type"] == "frame_result" and result["frame_id"] == 1
    assert ctx["engine"].calls == 1


@pytest.mark.security
def test_frame_rate_limit(client, ctx, monkeypatch):
    monkeypatch.setattr(get_settings(), "face_ws_min_frame_interval_ms", 1000)
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(3))
        assert ws.receive_json()["type"] == "frame_result"
        ws.send_bytes(make_frame(3))
        assert ws.receive_json()["type"] == "processing_busy"


@pytest.mark.security
def test_text_message_after_auth_is_error(client, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_text("{bozuk json")
        assert ws.receive_json()["type"] == "error"
        ws.send_bytes(make_frame(3))
        assert ws.receive_json()["type"] == "frame_result"


# --- Bağlantı sırasında değişen durum ----------------------------------------------


@pytest.fixture
def recheck_always(monkeypatch):
    monkeypatch.setattr(get_settings(), "face_ws_recheck_seconds", 0)


def test_session_end_closes_with_session_closed(client, ctx, recheck_always):
    h = ctx["setup"]["teacher_headers"]
    with ready_ws(client, ctx) as ws:
        response = client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end?force=true", headers=h)
        assert response.status_code == 200
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["type"] == "session_closed"
        expect_close(ws, 4409)


@pytest.mark.security
def test_closed_session_accepts_no_attendance(client, db, ctx):
    # Yeniden denetim aralığı uzun olsa bile kapanmış oturuma kayıt yazılmamalı.
    with ready_ws(client, ctx) as ws:
        db.execute(update(type(ctx["session"])).values(status=AttendanceSessionStatus.ENDED))
        db.commit()
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["type"] == "session_closed"
        expect_close(ws, 4409)
    assert records(db) == 0


@pytest.mark.security
def test_logout_closes_4401(client, ctx, recheck_always):
    h = ctx["setup"]["teacher_headers"]
    with ready_ws(client, ctx) as ws:
        assert client.post("/api/v1/auth/logout", headers=h).status_code == 204
        ws.send_bytes(make_frame(1))
        message = ws.receive_json()
        assert message["type"] == "error" and message["code"] == "unauthorized"
        expect_close(ws, 4401)


@pytest.mark.security
def test_deactivated_user_closes_4401(client, db, ctx, recheck_always):
    with ready_ws(client, ctx) as ws:
        db.execute(update(User).where(User.username == "hoca").values(is_active=False))
        db.commit()
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["code"] == "unauthorized"
        expect_close(ws, 4401)


@pytest.mark.security
def test_course_reassigned_closes_4403(client, db, ctx, recheck_always):
    other = Teacher(full_name="Yeni Hoca", email="yeni.hoca@example.com")
    db.add(other)
    db.commit()
    with ready_ws(client, ctx) as ws:
        db.execute(update(Course).where(Course.id == ctx["setup"]["course"]["id"]).values(teacher_id=other.id))
        db.commit()
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["code"] == "forbidden"
        expect_close(ws, 4403)
    assert records(db) == 0


def test_client_disconnect_is_clean(client, ctx, caplog):
    caplog.set_level(logging.INFO)
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors == []


@pytest.mark.security
def test_frames_not_logged(client, ctx, caplog):
    caplog.set_level(logging.DEBUG)
    frame = make_frame(1)
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(frame)
        ws.receive_json()
        ws.send_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        ws.receive_json()
    text = caplog.text
    assert "PNG" not in text and "IHDR" not in text and frame[:32].hex() not in text


# --- İnceleme bulguları I3 / M1 / M2 ------------------------------------------------


@pytest.fixture
def fast_watchdog(monkeypatch):
    monkeypatch.setattr(get_settings(), "face_ws_recheck_seconds", 0.2)


@pytest.mark.security
def test_idle_connection_closed_after_logout(client, ctx, fast_watchdog):
    """I3: kare göndermeyen bağlantı da çıkıştan sonra kapanmalı."""
    with ready_ws(client, ctx) as ws:
        assert client.post("/api/v1/auth/logout", headers=ctx["setup"]["teacher_headers"]).status_code == 204
        message = ws.receive_json()  # kare göndermeden
        assert message["type"] == "error" and message["code"] == "unauthorized"
        expect_close(ws, 4401)


@pytest.mark.security
def test_idle_connection_closed_after_session_end(client, ctx, fast_watchdog):
    h = ctx["setup"]["teacher_headers"]
    with ready_ws(client, ctx) as ws:
        assert client.post(f"/api/v1/attendance/sessions/{ctx['session'].id}/end?force=true", headers=h).status_code == 200
        assert ws.receive_json()["type"] == "session_closed"
        expect_close(ws, 4409)


@pytest.mark.security
def test_huge_auth_message_rejected_cleanly(client, ctx, caplog):
    """M1: devasa/iç içe JSON ile kimlik doğrulama mesajı işleyiciyi çökertmemeli."""
    caplog.set_level(logging.ERROR)
    with connect(client, ctx) as ws:
        ws.send_text("[" * 1_000_000)
        message = ws.receive_json()
        assert message["type"] == "error" and message["code"] == "unauthorized"
        expect_close(ws, 4401)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_uvicorn_ws_message_size_limited():
    """M2: uvicorn varsayılanı 16 MiB'lik mesajları belleğe alır; sınır kare sınırının biraz üstüne çekilmeli."""
    from pathlib import Path

    for path in ("Dockerfile", "compose.yaml"):
        text = Path(path).read_text(encoding="utf-8")
        assert "--ws-max-size 2400000" in text, path


@pytest.mark.security
def test_revoked_student_not_named_after_being_recorded(client, db, ctx):
    """M6: yoklaması yazılmış öğrencinin kaydı iptal edilince sonraki karede adı dönmemeli."""
    from app.models import FaceEnrollment
    from app.models.enums import FaceEnrollmentStatus

    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        assert ws.receive_json()["faces"][0]["result"] == "recognized_and_recorded"
        db.execute(update(FaceEnrollment).where(FaceEnrollment.student_id == ctx["ids"][0])
                   .values(enrollment_status=FaceEnrollmentStatus.REVOKED))
        db.commit()
        ws.send_bytes(make_frame(1))
        face = ws.receive_json()["faces"][0]
    assert face["result"] == "unknown_face" and "student" not in face


def test_boxes_are_in_sent_frame_coordinates(client, ctx):
    """M7: büyük kare işleme için küçültülse de kutular istemcinin gönderdiği karenin koordinatlarında dönmeli."""
    ctx["engine"].fallback = [FaceAnalysis((100, 50, 200, 200), 0.95, unit_vector(120))]  # 1280x720'de
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(250, size=(1920, 1080), fmt="jpg", flat=True))
        message = ws.receive_json()
    assert message["frame_size"] == [1920, 1080]
    assert message["faces"][0]["box"] == [150, 75, 300, 300]


def test_frame_size_reported_for_unscaled_frames(client, ctx):
    with ready_ws(client, ctx) as ws:
        ws.send_bytes(make_frame(1))
        message = ws.receive_json()
        ws.send_bytes(make_frame(5))
        empty = ws.receive_json()
    assert message["frame_size"] == [320, 240] and message["faces"][0]["box"] == list(BOX)
    assert empty["type"] == "no_face_detected" and empty["frame_size"] == [320, 240]
