from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, DbSession, Pagination, forbidden, not_found
from app.core.config import get_settings
from app.models.enums import FaceEnrollmentStatus, UserRole
from app.models.face_enrollment import FaceEnrollment
from app.models.student import Student
from app.schemas.common import error_responses
from app.schemas.face import FaceEnrollmentCreate, FaceEnrollmentResponse
from app.services import access, enrollment_service
from app.services.enrollment_service import EnrollmentError

router = APIRouter(
    prefix="/api/v1/face-enrollments", tags=["Face Enrollment"], responses=error_responses(401, 403)
)


def _error(error: EnrollmentError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.message)


def _student(db: DbSession, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Öğrenci")
    return student


def _enrollment(db: DbSession, student_id: int) -> FaceEnrollment:
    _student(db, student_id)
    enrollment = enrollment_service.get_enrollment(db, student_id)
    if enrollment is None:
        raise not_found("Yüz kaydı")
    return enrollment


@router.post(
    "/students/{student_id}",
    response_model=FaceEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409),
    summary="Yüz kaydı başlat (admin, açık rıza zorunlu)",
    description="Öğrencinin açık rızası `consent_confirmed: true` ile beyan edilir; rıza zamanı ve kaydeden admin saklanır.",
)
def create_enrollment(student_id: int, body: FaceEnrollmentCreate, admin: AdminUser, db: DbSession):
    student = _student(db, student_id)
    try:
        return enrollment_service.create(db, student, admin)
    except EnrollmentError as error:
        raise _error(error) from None


@router.post(
    "/students/{student_id}/samples",
    response_model=FaceEnrollmentResponse,
    responses={**error_responses(404, 409), 422: {"description": "Görüntü veya kalite hatası"},
               503: {"description": "Yüz tanıma motoru veya şifreleme anahtarı yok"}},
    summary="Yüz örneği ekle (admin)",
    description=(
        "Tek bir JPEG/PNG fotoğraf yüklenir. Görüntü yalnızca bellekte işlenir ve hiçbir yerde saklanmaz; "
        "yalnızca şifrelenmiş yüz vektörü kaydedilir. Fotoğrafta tam olarak bir net yüz olmalıdır."
    ),
)
def add_sample(student_id: int, admin: AdminUser, db: DbSession, file: Annotated[UploadFile, File()]):
    enrollment = _enrollment(db, student_id)
    data = file.file.read(get_settings().face_max_frame_bytes + 1)
    try:
        return enrollment_service.add_sample(db, enrollment, data, admin)
    except EnrollmentError as error:
        raise _error(error) from None
    finally:
        del data


@router.post(
    "/students/{student_id}/activate",
    response_model=FaceEnrollmentResponse,
    responses=error_responses(404, 409),
    summary="Yüz kaydını etkinleştir (admin)",
)
def activate_enrollment(student_id: int, admin: AdminUser, db: DbSession):
    try:
        return enrollment_service.activate(db, _enrollment(db, student_id), admin)
    except EnrollmentError as error:
        raise _error(error) from None


@router.post(
    "/students/{student_id}/revoke",
    response_model=FaceEnrollmentResponse,
    responses=error_responses(404, 409),
    summary="Yüz kaydını iptal et (admin)",
    description="Kayıt tanımada artık kullanılmaz ve şifreli yüz verisi hemen silinir.",
)
def revoke_enrollment(student_id: int, admin: AdminUser, db: DbSession):
    try:
        return enrollment_service.revoke(db, _enrollment(db, student_id), admin)
    except EnrollmentError as error:
        raise _error(error) from None


@router.delete(
    "/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Yüz kaydını ve biyometrik veriyi sil (admin)",
)
def delete_enrollment(student_id: int, admin: AdminUser, db: DbSession):
    enrollment_service.delete(db, _enrollment(db, student_id), admin)


@router.get(
    "/students/{student_id}",
    response_model=FaceEnrollmentResponse,
    responses=error_responses(404),
    summary="Yüz kaydı durumu (admin veya öğrencinin kendisi)",
)
def get_enrollment(student_id: int, user: CurrentUser, db: DbSession):
    if user.role != UserRole.ADMIN and access.student_id_of(user) != student_id:
        raise forbidden()
    return _enrollment(db, student_id)


@router.get(
    "",
    response_model=list[FaceEnrollmentResponse],
    summary="Yüz kayıtlarını listele (admin)",
)
def list_enrollments(
    admin: AdminUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    status_filter: Annotated[FaceEnrollmentStatus | None, Query(alias="status")] = None,
):
    statement = select(FaceEnrollment).order_by(FaceEnrollment.id)
    if status_filter is not None:
        statement = statement.where(FaceEnrollment.enrollment_status == status_filter)
    return pagination.apply(db, statement, response)
