from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession, Pagination, StaffUser, conflict, not_found
from app.models.classroom import Classroom
from app.models.course import CourseSchedule
from app.schemas.classroom import ClassroomCreate, ClassroomResponse, ClassroomUpdate
from app.schemas.common import error_responses
from app.schemas.course import ScheduleResponse
from app.services import audit_service

router = APIRouter(prefix="/api/v1/classrooms", tags=["Classrooms"], responses=error_responses(401, 403))

DUPLICATE_MESSAGE = "Bu adla kayıtlı bir derslik zaten var."


def _get_classroom(db: DbSession, classroom_id: int) -> Classroom:
    classroom = db.get(Classroom, classroom_id)
    if classroom is None:
        raise not_found("Derslik")
    return classroom


@router.post(
    "",
    response_model=ClassroomResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409),
    summary="Derslik ekle (admin)",
)
def create_classroom(payload: ClassroomCreate, admin: AdminUser, db: DbSession):
    classroom = Classroom(**payload.model_dump())
    db.add(classroom)
    try:
        db.flush()
        audit_service.record(
            db, admin, "created", "classroom", classroom.id, f"Derslik eklendi: {classroom.classroom_name}"
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(classroom)
    return classroom


@router.get("", response_model=list[ClassroomResponse], summary="Derslikleri listele (admin, öğretmen)")
def list_classrooms(
    user: StaffUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    search: str | None = None,
):
    statement = select(Classroom).order_by(Classroom.classroom_name)
    if search:
        statement = statement.where(Classroom.classroom_name.ilike(f"%{search.strip()}%"))
    return pagination.apply(db, statement, response)


@router.get(
    "/{classroom_id}", response_model=ClassroomResponse, responses=error_responses(404), summary="Derslik detayı"
)
def get_classroom(classroom_id: int, user: StaffUser, db: DbSession):
    return _get_classroom(db, classroom_id)


@router.patch(
    "/{classroom_id}",
    response_model=ClassroomResponse,
    responses=error_responses(404, 409),
    summary="Dersliği güncelle (admin)",
)
def update_classroom(classroom_id: int, payload: ClassroomUpdate, admin: AdminUser, db: DbSession):
    classroom = _get_classroom(db, classroom_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(classroom, field, value)
    audit_service.record(
        db, admin, "updated", "classroom", classroom.id, f"Derslik güncellendi: {classroom.classroom_name}"
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(classroom)
    return classroom


@router.delete(
    "/{classroom_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 409),
    summary="Dersliği sil (admin)",
    description="Ders programındaki kullanımları da silinir. Yoklama oturumu yapılmış derslik silinemez (409).",
)
def delete_classroom(classroom_id: int, admin: AdminUser, db: DbSession):
    classroom = _get_classroom(db, classroom_id)
    audit_service.record(
        db, admin, "deleted", "classroom", classroom.id, f"Derslik silindi: {classroom.classroom_name}"
    )
    db.delete(classroom)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Bu derslikte yoklama oturumu yapıldığı için silinemez.") from None


@router.get(
    "/{classroom_id}/schedules",
    response_model=list[ScheduleResponse],
    responses=error_responses(404),
    summary="Dersliğin haftalık programı",
)
def list_classroom_schedules(classroom_id: int, user: StaffUser, db: DbSession):
    _get_classroom(db, classroom_id)
    statement = (
        select(CourseSchedule)
        .where(CourseSchedule.classroom_id == classroom_id)
        .order_by(CourseSchedule.weekday, CourseSchedule.start_time)
    )
    return list(db.scalars(statement))
