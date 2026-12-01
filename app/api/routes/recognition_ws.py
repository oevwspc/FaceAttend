"""Canlı yüz tanıma WebSocket ucu.

Protokol: docs/websocket-protocol.md. Özet:
1. İstemci bağlanır, ilk mesaj olarak {"type": "auth", "token": "<JWT>"} gönderir.
2. Sunucu öğretmeni ve oturumu doğrular, {"type": "ready", ...} gönderir.
3. İstemci kareleri ikili (binary) mesaj olarak gönderir (JPEG/PNG); her cevaptan sonra yenisini gönderir.

Bağlantı başına aynı anda tek kare işlenir; işlem sürerken veya en kısa kare aralığı dolmadan gelen
kare kuyruğa alınmaz, `processing_busy` ile atılır. Kareler yalnızca bellekte işlenir ve loglanmaz.
Eşzamanlı model çıkarımı süreç genelinde model havuzu (FACE_MAX_CONCURRENT_INFERENCES) ile sınırlıdır.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, WebSocket
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketState

from app.api.deps import authenticate_token
from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.face import crypto
from app.face.crypto import FaceCryptoUnavailable
from app.face.engine import FaceAnalysis, FaceEngine, FaceEngineUnavailable, get_face_engine
from app.face.image import MAX_LONG_SIDE, MAX_SHORT_SIDE, InvalidImage, decode_frame
from app.face.matcher import Decision, Gallery, match_faces
from app.models.attendance import AttendanceSession
from app.models.enums import AttendanceSessionStatus
from app.models.user import User, UserSession
from app.services import access, recognition_service
from app.services.recognition_service import DUPLICATE, FaceOutcome, SessionClosed

logger = logging.getLogger("faceattend.recognition.ws")

router = APIRouter()

MAX_AUTH_MESSAGE_CHARS = 8192  # JWT + JSON için fazlasıyla yeterli; daha büyüğü ayrıştırılmaz
MIN_WATCHDOG_INTERVAL_SECONDS = 0.1

CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404
CLOSE_SESSION_CLOSED = 4409
CLOSE_UNAVAILABLE = 4503

MESSAGES = {
    "unauthorized": "Kimlik doğrulanamadı veya oturumunuz sona erdi. Lütfen tekrar giriş yapın.",
    "forbidden": "Bu yoklama oturumunda tanıma yapma yetkiniz yok.",
    "not_found": "Yoklama oturumu bulunamadı.",
    "session_closed": "Yoklama oturumu aktif değil.",
    "engine_unavailable": "Yüz tanıma şu anda kullanılamıyor (model dosyaları veya şifreleme anahtarı eksik).",
    "unexpected_message": "Beklenmeyen mesaj; kareler ikili (binary) mesaj olarak gönderilmelidir.",
    "processing_busy": "Önceki kare işleniyor veya kareler çok sık gönderiliyor; bu kare atlandı.",
    "internal": "Kare işlenirken beklenmeyen bir hata oluştu.",
}


class _Closed(Exception):
    """Bağlantı sunucu tarafından kapatıldı."""


@dataclass
class _Auth:
    user_id: int
    user_session_id: str
    course_id: int


class _Refusal(Exception):
    def __init__(self, kind: str, close_code: int):
        super().__init__(kind)
        self.kind = kind
        self.close_code = close_code


def _check_access(user_id: int, user_session_id: str, session_id: int) -> int:
    """Kullanıcı oturumu geçerli mi, kullanıcı aktif mi, dersi yönetebiliyor mu, yoklama aktif mi? course_id döner."""
    with SessionLocal() as db:
        user_session = db.get(UserSession, user_session_id)
        user = db.get(User, user_id)
        if (
            user_session is None
            or user_session.revoked_at is not None
            or user_session.expires_at <= datetime.now(UTC)
            or user is None
            or not user.is_active
        ):
            raise _Refusal("unauthorized", CLOSE_UNAUTHORIZED)
        session = db.get(AttendanceSession, session_id)
        if session is None:
            raise _Refusal("not_found", CLOSE_NOT_FOUND)
        if not access.can_manage_course(user, session.course):
            raise _Refusal("forbidden", CLOSE_FORBIDDEN)
        if session.status != AttendanceSessionStatus.ACTIVE:
            raise _Refusal("session_closed", CLOSE_SESSION_CLOSED)
        return session.course_id


def _authenticate(token: str, session_id: int) -> _Auth:
    with SessionLocal() as db:
        try:
            context = authenticate_token(db, token)
        except HTTPException:
            raise _Refusal("unauthorized", CLOSE_UNAUTHORIZED) from None
        user_id, user_session_id = context.user.id, context.session.id
    course_id = _check_access(user_id, user_session_id, session_id)
    return _Auth(user_id, user_session_id, course_id)


def _load_gallery(course_id: int) -> Gallery:
    with SessionLocal() as db:
        return recognition_service.load_gallery(db, course_id)


def _analyze(engine: FaceEngine, data: bytes) -> list[FaceAnalysis]:
    image = decode_frame(data)
    try:
        return engine.analyze(image)
    finally:
        del image


def _apply(session_id: int, actor_id: int, faces: list[FaceAnalysis], matches) -> list[dict]:
    with SessionLocal() as db:
        outcomes = recognition_service.apply_matches(db, session_id, actor_id, faces, matches)
        return [outcome.to_message() for outcome in outcomes]


class RecognitionConnection:
    def __init__(self, websocket: WebSocket, session_id: int):
        self.ws = websocket
        self.session_id = session_id
        self.settings = get_settings()
        self.send_lock = asyncio.Lock()
        self.closed = False
        self.processing: asyncio.Task | None = None
        self.frame_id = 0
        self.last_frame_started = 0.0
        self.last_check = 0.0
        self.last_gallery = 0.0
        self.recorded: dict[int, dict] = {}  # öğrenci -> önceki "duplicate" mesajı için bilgiler
        self.auth: _Auth | None = None
        self.engine: FaceEngine | None = None
        self.gallery: Gallery | None = None

    # --- gönderme / kapatma ---

    async def send(self, message: dict) -> None:
        if self.closed:
            return
        async with self.send_lock:
            if self.ws.application_state == WebSocketState.CONNECTED:
                await self.ws.send_json(message)

    async def refuse(self, kind: str, close_code: int) -> None:
        message_type = "session_closed" if kind == "session_closed" else "error"
        message = {"type": message_type, "message": MESSAGES[kind]}
        if message_type == "error":
            message["code"] = kind
        await self.send(message)
        await self.close(close_code)

    async def close(self, code: int) -> None:
        if self.closed:
            return
        self.closed = True
        async with self.send_lock:
            if self.ws.application_state == WebSocketState.CONNECTED:
                await self.ws.close(code)

    # --- akış ---

    async def run(self) -> None:
        watchdog: asyncio.Task | None = None
        try:
            if await self._handshake():
                # Kare gelmese de yetki ve oturum düzenli denetlenir (çıkış, yetki kaybı, oturum sonu).
                watchdog = asyncio.create_task(self._watchdog())
                await self._receive_loop()
        finally:
            for task in (watchdog, self.processing):
                if task is not None and not task.done():
                    task.cancel()
            self.gallery = None
            self.recorded.clear()

    async def _watchdog(self) -> None:
        while not self.closed:
            await asyncio.sleep(max(self.settings.face_ws_recheck_seconds, MIN_WATCHDOG_INTERVAL_SECONDS))
            if self.closed:
                return
            try:
                await run_in_threadpool(_check_access, self.auth.user_id, self.auth.user_session_id, self.session_id)
            except _Refusal as refusal:
                await self.refuse(refusal.kind, refusal.close_code)
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Bağlantı yeniden denetlenemedi (oturum %s)", self.session_id)
            self.last_check = time.monotonic()

    async def _handshake(self) -> bool:
        try:
            message = await asyncio.wait_for(self.ws.receive(), timeout=self.settings.face_ws_auth_timeout_seconds)
        except TimeoutError:
            await self.refuse("unauthorized", CLOSE_UNAUTHORIZED)
            return False
        if message["type"] == "websocket.disconnect":
            self.closed = True
            return False
        token = None
        text = message.get("text")
        if text is not None and len(text) <= MAX_AUTH_MESSAGE_CHARS:
            try:
                payload = json.loads(text)
                if isinstance(payload, dict) and payload.get("type") == "auth":
                    token = payload.get("token")
            except (ValueError, RecursionError):
                token = None
        if not isinstance(token, str) or not token:
            await self.refuse("unauthorized", CLOSE_UNAUTHORIZED)
            return False
        try:
            self.auth = await run_in_threadpool(_authenticate, token, self.session_id)
        except _Refusal as refusal:
            await self.refuse(refusal.kind, refusal.close_code)
            return False
        try:
            crypto.get_cipher()
            self.engine = await run_in_threadpool(get_face_engine)
            self.gallery = await run_in_threadpool(_load_gallery, self.auth.course_id)
        except (FaceCryptoUnavailable, FaceEngineUnavailable):
            await self.refuse("engine_unavailable", CLOSE_UNAVAILABLE)
            return False
        now = time.monotonic()
        self.last_check = self.last_gallery = now
        await self.send({
            "type": "ready",
            "session_id": self.session_id,
            "candidate_count": len(self.gallery),
            "limits": {
                "max_frame_bytes": self.settings.face_max_frame_bytes,
                "max_width": MAX_LONG_SIDE,
                "max_height": MAX_SHORT_SIDE,
                "min_frame_interval_ms": self.settings.face_ws_min_frame_interval_ms,
            },
        })
        return True

    async def _receive_loop(self) -> None:
        while not self.closed:
            try:
                message = await self.ws.receive()
            except RuntimeError:  # bağlantı kapatıldıktan sonra
                return
            if message["type"] == "websocket.disconnect":
                self.closed = True
                return
            data = message.get("bytes")
            if data is None:
                await self.send({"type": "error", "code": "unexpected_message", "message": MESSAGES["unexpected_message"]})
                continue
            now = time.monotonic()
            busy = self.processing is not None and not self.processing.done()
            too_soon = (now - self.last_frame_started) * 1000 < self.settings.face_ws_min_frame_interval_ms
            if busy or too_soon:
                await self.send({"type": "processing_busy", "message": MESSAGES["processing_busy"]})
                continue
            self.last_frame_started = now
            self.frame_id += 1
            self.processing = asyncio.create_task(self._process(self.frame_id, data))
            del data

    async def _process(self, frame_id: int, data: bytes) -> None:
        started = time.perf_counter()
        try:
            await self._recheck_if_due()
            faces = await run_in_threadpool(_analyze, self.engine, data)
            del data
            if not faces:
                await self.send({"type": "no_face_detected", "frame_id": frame_id, "processing_ms": _ms(started)})
                return
            results = await self._decide(faces)
            await self.send(
                {"type": "frame_result", "frame_id": frame_id, "processing_ms": _ms(started), "faces": results}
            )
        except InvalidImage as error:
            await self.send({"type": "invalid_frame", "frame_id": frame_id, "code": error.code, "message": error.message})
        except _Refusal as refusal:
            await self.refuse(refusal.kind, refusal.close_code)
        except SessionClosed:
            await self.refuse("session_closed", CLOSE_SESSION_CLOSED)
        except (FaceCryptoUnavailable, FaceEngineUnavailable):
            await self.refuse("engine_unavailable", CLOSE_UNAVAILABLE)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Kare işlenemedi (oturum %s, kare %s)", self.session_id, frame_id)
            await self.send({"type": "error", "code": "internal", "message": MESSAGES["internal"]})

    async def _recheck_if_due(self) -> None:
        now = time.monotonic()
        if now - self.last_check >= self.settings.face_ws_recheck_seconds:
            await run_in_threadpool(_check_access, self.auth.user_id, self.auth.user_session_id, self.session_id)
            self.last_check = now
        if now - self.last_gallery >= self.settings.face_gallery_refresh_seconds:
            self.gallery = await run_in_threadpool(_load_gallery, self.auth.course_id)
            self.last_gallery = now

    async def _decide(self, faces: list[FaceAnalysis]) -> list[dict]:
        settings = self.settings
        matches = match_faces(
            self.gallery, [face.embedding for face in faces],
            settings.face_match_low_threshold, settings.face_match_high_threshold,
        )
        results: list[dict | None] = [None] * len(faces)
        pending_indices = []
        for index, (face, match) in enumerate(zip(faces, matches, strict=True)):
            cached = self.recorded.get(match.student_id) if match.decision != Decision.UNKNOWN else None
            if cached is not None:
                # Bu bağlantıda yoklaması zaten yazılmış öğrenci: veritabanına gitmeden tekrar sonucu.
                results[index] = {
                    "result": DUPLICATE, "box": list(face.box), "detection_score": round(face.score, 4),
                    **cached, "similarity": round(match.similarity, 4),
                }
            else:
                pending_indices.append(index)
        if pending_indices:
            messages = await run_in_threadpool(
                _apply, self.session_id, self.auth.user_id,
                [faces[i] for i in pending_indices], [matches[i] for i in pending_indices],
            )
            for index, message in zip(pending_indices, messages, strict=True):
                results[index] = message
                if message["result"] in ("recognized_and_recorded", DUPLICATE):
                    self.recorded[message["student"]["id"]] = {
                        "student": message["student"],
                        "attendance_status": message.get("attendance_status"),
                        "record_id": message.get("record_id"),
                    }
        return results  # type: ignore[return-value]


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


@router.websocket("/api/v1/attendance/sessions/{session_id}/recognize")
async def recognize(websocket: WebSocket, session_id: int):
    await websocket.accept()
    await RecognitionConnection(websocket, session_id).run()


__all__ = ["router", "FaceOutcome"]
