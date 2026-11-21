from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession, Pagination, conflict, forbidden, not_found
from app.models.course import Course
from app.models.enums import UserRole
from app.models.teacher import Teacher
from app.schemas.common import error_responses
from app.schemas.course import CourseResponse
from app.schemas.teacher import TeacherCreate, TeacherResponse, TeacherUpdate
from app.services import access, audit_service

router = APIRouter(prefix="/api/v1/teachers", tags=["Teachers"], responses=error_responses(401, 403))

DUPLICATE_MESSAGE = "Bu e-posta ile kayıtlı bir öğretmen zaten var."


def _get_visible_teacher(db: DbSession, user: CurrentUser, teacher_id: int) -> Teacher:
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise not_found("Öğretmen")
    if user.role != UserRole.ADMIN and access.teacher_id_of(user) != teacher_id:
        raise forbidden()
    return teacher


@router.post(
    "",
    response_model=TeacherResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409),
    summary="Öğretmen ekle (admin)",
    description="Öğretmenin giriş yapabilmesi için ayrıca `POST /api/v1/users` ile `teacher_id` verilerek hesap açılır.",
)
def create_teacher(payload: TeacherCreate, admin: AdminUser, db: DbSession):
    teacher = Teacher(**payload.model_dump())
    db.add(teacher)
    try:
        db.flush()
        audit_service.record(db, admin, "created", "teacher", teacher.id, f"Öğretmen eklendi: {teacher.full_name}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(teacher)
    return teacher


@router.get("", response_model=list[TeacherResponse], summary="Öğretmenleri listele (admin)")
def list_teachers(
    admin: AdminUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    search: str | None = None,
):
    statement = select(Teacher).order_by(Teacher.id)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(Teacher.full_name.ilike(pattern), Teacher.email.ilike(pattern)))
    return pagination.apply(db, statement, response)


@router.get(
    "/{teacher_id}",
    response_model=TeacherResponse,
    responses=error_responses(404),
    summary="Öğretmen detayı (admin veya öğretmenin kendisi)",
)
def get_teacher(teacher_id: int, user: CurrentUser, db: DbSession):
    return _get_visible_teacher(db, user, teacher_id)


@router.patch(
    "/{teacher_id}",
    response_model=TeacherResponse,
    responses=error_responses(404, 409),
    summary="Öğretmeni güncelle (admin)",
)
def update_teacher(teacher_id: int, payload: TeacherUpdate, admin: AdminUser, db: DbSession):
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise not_found("Öğretmen")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(teacher, field, value)
    audit_service.record(db, admin, "updated", "teacher", teacher.id, f"Öğretmen güncellendi: {teacher.full_name}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(teacher)
    return teacher


@router.delete(
    "/{teacher_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Öğretmeni sil (admin)",
    description="Öğretmenin dersleri silinmez; ders-öğretmen ataması kaldırılır.",
)
def delete_teacher(teacher_id: int, admin: AdminUser, db: DbSession):
    teacher = db.get(Teacher, teacher_id)
    if teacher is None:
        raise not_found("Öğretmen")
    audit_service.record(db, admin, "deleted", "teacher", teacher.id, f"Öğretmen silindi: {teacher.full_name}")
    db.delete(teacher)
    db.commit()


@router.get(
    "/{teacher_id}/courses",
    response_model=list[CourseResponse],
    responses=error_responses(404),
    summary="Öğretmene atanmış dersler",
)
def list_teacher_courses(teacher_id: int, user: CurrentUser, db: DbSession):
    _get_visible_teacher(db, user, teacher_id)
    return list(db.scalars(select(Course).where(Course.teacher_id == teacher_id).order_by(Course.course_code)))
