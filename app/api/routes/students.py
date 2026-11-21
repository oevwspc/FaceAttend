from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession, Pagination, conflict, forbidden, not_found
from app.models.course import Course, CourseEnrollment
from app.models.student import Student
from app.schemas.common import error_responses
from app.schemas.course import CourseResponse
from app.schemas.student import StudentCreate, StudentResponse, StudentUpdate
from app.services import access, audit_service

router = APIRouter(prefix="/api/v1/students", tags=["Students"], responses=error_responses(401, 403))

DUPLICATE_MESSAGE = "Bu öğrenci numarası veya e-posta zaten kayıtlı."


def _get_visible_student(db: DbSession, user: CurrentUser, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Öğrenci")
    if not access.can_view_student(db, user, student_id):
        raise forbidden()
    return student


@router.post(
    "",
    response_model=StudentResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409),
    summary="Öğrenci ekle (admin)",
)
def create_student(student_data: StudentCreate, admin: AdminUser, db: DbSession):
    student = Student(**student_data.model_dump())
    db.add(student)
    try:
        db.flush()
        audit_service.record(
            db, admin, "created", "student", student.id, f"Öğrenci eklendi: {student.full_name} ({student.student_number})"
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(student)
    return student


@router.get(
    "",
    response_model=list[StudentResponse],
    summary="Öğrencileri listele",
    description=(
        "Admin tüm öğrencileri, öğretmen yalnızca kendi derslerine kayıtlı öğrencileri görür. "
        "Toplam kayıt sayısı `X-Total-Count` başlığında döner."
    ),
)
def list_students(
    user: CurrentUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    search: str | None = None,
    course_id: int | None = None,
):
    statement = access.filter_students(select(Student), user).order_by(Student.id)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(Student.full_name.ilike(pattern), Student.student_number.ilike(pattern), Student.email.ilike(pattern))
        )
    if course_id is not None:
        statement = statement.where(
            Student.id.in_(select(CourseEnrollment.student_id).where(CourseEnrollment.course_id == course_id))
        )
    return pagination.apply(db, statement, response)


@router.get("/{student_id}", response_model=StudentResponse, responses=error_responses(404), summary="Öğrenci detayı")
def get_student(student_id: int, user: CurrentUser, db: DbSession):
    return _get_visible_student(db, user, student_id)


@router.patch(
    "/{student_id}",
    response_model=StudentResponse,
    responses=error_responses(404, 409),
    summary="Öğrenciyi güncelle (admin)",
)
def update_student(student_id: int, payload: StudentUpdate, admin: AdminUser, db: DbSession):
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Öğrenci")
    changes = payload.model_dump(exclude_unset=True)
    for field in ("full_name", "student_number"):
        if changes.get(field) is not None:
            setattr(student, field, changes[field])
    if "email" in changes:
        student.email = changes["email"]
    audit_service.record(db, admin, "updated", "student", student.id, f"Öğrenci güncellendi: {student.full_name}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(student)
    return student


@router.delete(
    "/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 409),
    summary="Öğrenciyi sil (admin)",
    description=(
        "Ders kayıtları ve yüz kaydı da silinir. Yoklama geçmişi olan öğrenci silinemez (409); "
        "geçmişin sessizce kaybolmasını önlemek için."
    ),
)
def delete_student(student_id: int, admin: AdminUser, db: DbSession):
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Öğrenci")
    audit_service.record(db, admin, "deleted", "student", student.id, f"Öğrenci silindi: {student.full_name}")
    db.delete(student)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Bu öğrencinin yoklama kayıtları olduğu için silinemez.") from None


@router.get(
    "/{student_id}/courses",
    response_model=list[CourseResponse],
    responses=error_responses(404),
    summary="Öğrencinin kayıtlı olduğu dersler",
)
def list_student_courses(student_id: int, user: CurrentUser, db: DbSession):
    _get_visible_student(db, user, student_id)
    statement = (
        select(Course)
        .join(CourseEnrollment, CourseEnrollment.course_id == Course.id)
        .where(CourseEnrollment.student_id == student_id)
        .order_by(Course.course_code)
    )
    return list(db.scalars(access.filter_courses(statement, user)))
