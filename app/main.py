import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routes.attendance import router as attendance_router
from app.api.routes.authentication import router as auth_router
from app.api.routes.candidates import router as candidate_router
from app.api.routes.classrooms import router as classroom_router
from app.api.routes.courses import router as course_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.face_enrollments import router as face_enrollment_router
from app.api.routes.recognition_ws import router as recognition_ws_router
from app.api.routes.reports import router as report_router
from app.api.routes.students import router as student_router
from app.api.routes.teachers import router as teacher_router
from app.api.routes.users import router as user_router
from app.core.config import DEV_SECRET_MARKER, get_settings
from app.database.connection import engine
from app.face.engine import face_engine_status

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("faceattend")

TAGS = [
    {"name": "System", "description": "Sağlık kontrolü"},
    {"name": "Authentication", "description": "Giriş, çıkış, parola ve oturum yönetimi (JWT)"},
    {"name": "Users", "description": "Kullanıcı hesapları — yalnızca admin"},
    {"name": "Students", "description": "Öğrenci kayıtları. Biyometrik veri bu cevaplarda yer almaz."},
    {"name": "Teachers", "description": "Öğretmen kayıtları"},
    {"name": "Courses", "description": "Dersler, öğretmen ataması, öğrenci kayıtları ve ders programı"},
    {"name": "Classrooms", "description": "Derslikler ve kapasiteleri"},
    {"name": "Attendance", "description": "Yoklama oturumları, kayıtlar, tekrar önleme ve manuel düzeltme geçmişi"},
    {"name": "Reports", "description": "Katılım istatistikleri ve CSV dışa aktarma"},
    {"name": "Dashboard", "description": "Pano istatistikleri (veritabanından anlık)"},
    {
        "name": "Face Enrollment",
        "description": "Rızaya dayalı yüz kaydı — yalnızca admin. Görüntüler saklanmaz; yüz vektörleri şifrelidir "
        "ve hiçbir cevapta yer almaz.",
    },
    {
        "name": "Recognition Review",
        "description": "Sınır puanlı yüz eşleşmeleri: öğretmen onayı/reddi. Benzerlik puanı olasılık değildir.",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Şema migration'ları uygulama başlamadan önce `python -m app.database.migrate` ile çalıştırılır.
    if DEV_SECRET_MARKER in settings.jwt_secret_key:
        logger.warning("Geliştirme JWT anahtarı kullanılıyor; üretimde JWT_SECRET_KEY değiştirilmelidir.")
    if not settings.face_encryption_key:
        logger.warning("FACE_ENCRYPTION_KEY tanımlı değil; yüz kaydı ve canlı tanıma uçları 503 döndürecek.")
    yield


app = FastAPI(
    title="FaceAttend API",
    description=(
        "Yüz tanıma destekli yoklama sistemi API'si.\n\n"
        "**Kimlik doğrulama:** `POST /api/v1/auth/login` ile alınan anahtar "
        "`Authorization: Bearer <token>` başlığıyla gönderilir. Swagger'da sağ üstteki **Authorize** "
        "düğmesine kullanıcı adı ve parolanızı girerek tüm endpoint'leri deneyebilirsiniz."
    ),
    version=settings.app_version,
    openapi_tags=TAGS,
    lifespan=lifespan,
)


@app.get(
    "/api/v1/health",
    tags=["System"],
    summary="Sağlık kontrolü",
    responses={503: {"description": "Veritabanına ulaşılamıyor"}},
)
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        logger.exception("Sağlık kontrolünde veritabanına ulaşılamadı")
        database = "unavailable"
    body = {"status": "ok" if database == "ok" else "degraded", "service": settings.app_name,
            "version": settings.app_version, "database": database, "face_recognition": face_engine_status()}
    return JSONResponse(body, status_code=200 if database == "ok" else 503)


app.include_router(auth_router)
app.include_router(user_router)
app.include_router(student_router)
app.include_router(teacher_router)
app.include_router(course_router)
app.include_router(classroom_router)
app.include_router(attendance_router)
app.include_router(report_router)
app.include_router(dashboard_router)
app.include_router(face_enrollment_router)
app.include_router(candidate_router)
app.include_router(recognition_ws_router)
