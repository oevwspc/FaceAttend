from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession, Pagination, conflict, forbidden, not_found
from app.models.classroom import Classroom
from app.models.course import Course, CourseEnrollment, CourseSchedule
from app.models.student import Student
from app.models.teacher import Teacher
from app.schemas.common import error_responses
from app.schemas.course import (
    CourseCreate,
    CourseDetailResponse,
    CourseResponse,
    CourseUpdate,
    EnrollStudentsRequest,
    EnrollStudentsResponse,
    ScheduleCreate,
    ScheduleResponse,
)
from app.schemas.student import StudentResponse
from app.schemas.teacher import TeacherResponse
from app.services import access, audit_service

router = APIRouter(prefix="/api/v1/courses", tags=["Courses"], responses=error_responses(401, 403))

DUPLICATE_MESSAGE = "Bu ders kodu zaten kayıtlı."


def _get_course(db: DbSession, course_id: int) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise not_found("Ders")
    return course


def _get_visible_course(db: DbSession, user: CurrentUser, course_id: int) -> Course:
    course = _get_course(db, course_id)
    if not access.can_view_course(db, user, course):
        raise forbidden()
    return course


def _ensure_teacher_exists(db: DbSession, teacher_id: int | None) -> None:
    if teacher_id is not None and db.get(Teacher, teacher_id) is None:
        raise not_found("Öğretmen")


@router.post(
    "",
    response_model=CourseResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409),
    summary="Ders ekle (admin)",
)
def create_course(payload: CourseCreate, admin: AdminUser, db: DbSession):
    _ensure_teacher_exists(db, payload.teacher_id)
    course = Course(**payload.model_dump())
    db.add(course)
    try:
        db.flush()
        audit_service.record(db, admin, "created", "course", course.id, f"Ders eklendi: {course.course_code}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(course)
    return course


@router.get(
    "",
    response_model=list[CourseResponse],
    summary="Dersleri listele",
    description="Admin tüm dersleri, öğretmen kendisine atanmış dersleri, öğrenci kayıtlı olduğu dersleri görür.",
)
def list_courses(
    user: CurrentUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    search: str | None = None,
    teacher_id: int | None = None,
):
    statement = access.filter_courses(select(Course), user).order_by(Course.course_code)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(Course.course_name.ilike(pattern), Course.course_code.ilike(pattern)))
    if teacher_id is not None:
        statement = statement.where(Course.teacher_id == teacher_id)
    return pagination.apply(db, statement, response)


@router.get(
    "/{course_id}", response_model=CourseDetailResponse, responses=error_responses(404), summary="Ders detayı"
)
def get_course(course_id: int, user: CurrentUser, db: DbSession):
    course = _get_visible_course(db, user, course_id)
    student_count = db.scalar(select(func.count()).where(CourseEnrollment.course_id == course.id))
    return CourseDetailResponse(
        **CourseResponse.model_validate(course).model_dump(),
        teacher=TeacherResponse.model_validate(course.teacher) if course.teacher else None,
        student_count=student_count,
    )


@router.patch(
    "/{course_id}",
    response_model=CourseResponse,
    responses=error_responses(404, 409),
    summary="Dersi güncelle / öğretmen ata (admin)",
    description="`teacher_id` alanına öğretmen kimliği vermek dersi o öğretmene atar; `null` atamayı kaldırır.",
)
def update_course(course_id: int, payload: CourseUpdate, admin: AdminUser, db: DbSession):
    course = _get_course(db, course_id)
    changes = payload.model_dump(exclude_unset=True)
    if "teacher_id" in changes:
        _ensure_teacher_exists(db, changes["teacher_id"])
        course.teacher_id = changes["teacher_id"]
    for field in ("course_name", "course_code"):
        if changes.get(field) is not None:
            setattr(course, field, changes[field])
    audit_service.record(db, admin, "updated", "course", course.id, f"Ders güncellendi: {course.course_code}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict(DUPLICATE_MESSAGE) from None
    db.refresh(course)
    return course


@router.delete(
    "/{course_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 409),
    summary="Dersi sil (admin)",
    description="Öğrenci kayıtları ve ders programı da silinir. Yoklama oturumu yapılmış ders silinemez (409).",
)
def delete_course(course_id: int, admin: AdminUser, db: DbSession):
    course = _get_course(db, course_id)
    audit_service.record(db, admin, "deleted", "course", course.id, f"Ders silindi: {course.course_code}")
    db.delete(course)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Bu ders için yoklama oturumu yapıldığı için silinemez.") from None


# --- Öğrenci kayıtları -------------------------------------------------------


@router.get(
    "/{course_id}/students",
    response_model=list[StudentResponse],
    responses=error_responses(404),
    summary="Derse kayıtlı öğrenciler (admin veya dersin öğretmeni)",
)
def list_course_students(course_id: int, user: CurrentUser, db: DbSession):
    course = _get_course(db, course_id)
    if not access.can_manage_course(user, course):
        raise forbidden()
    statement = (
        select(Student)
        .join(CourseEnrollment, CourseEnrollment.student_id == Student.id)
        .where(CourseEnrollment.course_id == course_id)
        .order_by(Student.full_name)
    )
    return list(db.scalars(statement))


@router.post(
    "/{course_id}/students",
    response_model=EnrollStudentsResponse,
    responses=error_responses(404),
    summary="Derse öğrenci kaydet (admin)",
    description="Zaten kayıtlı olan öğrenciler atlanır ve `already_enrolled` listesinde döner.",
)
def enroll_students(course_id: int, payload: EnrollStudentsRequest, admin: AdminUser, db: DbSession):
    course = _get_course(db, course_id)
    requested = list(dict.fromkeys(payload.student_ids))
    existing_students = set(db.scalars(select(Student.id).where(Student.id.in_(requested))))
    missing = [sid for sid in requested if sid not in existing_students]
    if missing:
        raise not_found(f"Öğrenci (id: {', '.join(map(str, missing))})")
    already = set(
        db.scalars(
            select(CourseEnrollment.student_id).where(
                CourseEnrollment.course_id == course_id, CourseEnrollment.student_id.in_(requested)
            )
        )
    )
    enrolled = [sid for sid in requested if sid not in already]
    db.add_all(CourseEnrollment(course_id=course_id, student_id=sid) for sid in enrolled)
    if enrolled:
        audit_service.record(
            db, admin, "enrolled", "course", course.id, f"{course.course_code} dersine {len(enrolled)} öğrenci kaydedildi"
        )
    db.commit()
    return EnrollStudentsResponse(enrolled=enrolled, already_enrolled=[sid for sid in requested if sid in already])


@router.delete(
    "/{course_id}/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Öğrencinin ders kaydını sil (admin)",
)
def unenroll_student(course_id: int, student_id: int, admin: AdminUser, db: DbSession):
    course = _get_course(db, course_id)
    enrollment = db.scalar(
        select(CourseEnrollment).where(CourseEnrollment.course_id == course_id, CourseEnrollment.student_id == student_id)
    )
    if enrollment is None:
        raise not_found("Ders kaydı")
    db.delete(enrollment)
    audit_service.record(db, admin, "unenrolled", "course", course.id, f"{course.course_code} dersinden kayıt silindi")
    db.commit()


# --- Ders programı -----------------------------------------------------------


@router.get(
    "/{course_id}/schedules",
    response_model=list[ScheduleResponse],
    responses=error_responses(404),
    summary="Dersin haftalık programı",
)
def list_schedules(course_id: int, user: CurrentUser, db: DbSession):
    _get_visible_course(db, user, course_id)
    statement = (
        select(CourseSchedule)
        .where(CourseSchedule.course_id == course_id)
        .order_by(CourseSchedule.weekday, CourseSchedule.start_time)
    )
    return list(db.scalars(statement))


@router.post(
    "/{course_id}/schedules",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409),
    summary="Ders programına saat ekle (admin)",
    description="Aynı derslikte aynı gün çakışan bir ders saati varsa 409 döner.",
)
def create_schedule(course_id: int, payload: ScheduleCreate, admin: AdminUser, db: DbSession):
    course = _get_course(db, course_id)
    if db.get(Classroom, payload.classroom_id) is None:
        raise not_found("Derslik")
    overlap = db.scalar(
        select(CourseSchedule.id).where(
            CourseSchedule.classroom_id == payload.classroom_id,
            CourseSchedule.weekday == payload.weekday,
            CourseSchedule.start_time < payload.end_time,
            CourseSchedule.end_time > payload.start_time,
        )
    )
    if overlap is not None:
        raise conflict("Bu derslik o gün ve saatte başka bir derse ayrılmış.")
    schedule = CourseSchedule(course_id=course_id, **payload.model_dump())
    db.add(schedule)
    db.flush()
    audit_service.record(db, admin, "scheduled", "course", course.id, f"{course.course_code} programına saat eklendi")
    db.commit()
    db.refresh(schedule)
    return schedule


@router.delete(
    "/{course_id}/schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404),
    summary="Ders programından saat sil (admin)",
)
def delete_schedule(course_id: int, schedule_id: int, admin: AdminUser, db: DbSession):
    schedule = db.get(CourseSchedule, schedule_id)
    if schedule is None or schedule.course_id != course_id:
        raise not_found("Ders programı kaydı")
    db.delete(schedule)
    db.commit()
