from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession, Pagination, forbidden, not_found
from app.models.attendance import AttendanceCorrection, AttendanceRecord, AttendanceSession
from app.models.classroom import Classroom
from app.models.course import Course, CourseEnrollment
from app.models.enums import AttendanceSessionStatus, RecognitionMethod
from app.models.student import Student
from app.schemas.attendance import (
    CorrectionResponse,
    RecordCreate,
    RecordCreateResponse,
    RecordResponse,
    RecordUpdate,
    RosterEntry,
    SessionCreate,
    SessionEndResponse,
    SessionResponse,
)
from app.schemas.common import error_responses
from app.services import access, attendance_service, audit_service, queries, recognition_service
from app.services.session_view import build_session_responses
from app.services.attendance_service import AttendanceError

router = APIRouter(prefix="/api/v1/attendance", tags=["Attendance"], responses=error_responses(401, 403))


def _http_error(error: AttendanceError) -> HTTPException:
    codes = {"conflict": status.HTTP_409_CONFLICT, "not_found": status.HTTP_404_NOT_FOUND}
    code = codes.get(error.code, status.HTTP_400_BAD_REQUEST)
    return HTTPException(status_code=code, detail=error.message)


def _get_session(db: DbSession, user: CurrentUser, session_id: int, manage: bool = False) -> AttendanceSession:
    session = db.get(AttendanceSession, session_id)
    if session is None:
        raise not_found("Yoklama oturumu")
    allowed = (
        access.can_manage_course(user, session.course) if manage else access.can_view_course(db, user, session.course)
    )
    if not allowed:
        raise forbidden()
    return session


def _get_record(db: DbSession, user: CurrentUser, record_id: int) -> AttendanceRecord:
    record = db.get(AttendanceRecord, record_id)
    if record is None:
        raise not_found("Yoklama kaydı")
    if not access.can_manage_course(user, record.session.course):
        raise forbidden()
    return record


def _correction_counts(db: DbSession, record_ids: list[int]) -> dict[int, int]:
    if not record_ids:
        return {}
    rows = db.execute(
        select(AttendanceCorrection.attendance_record_id, func.count())
        .where(AttendanceCorrection.attendance_record_id.in_(record_ids))
        .group_by(AttendanceCorrection.attendance_record_id)
    )
    return dict(rows.all())


# --- Oturumlar ---------------------------------------------------------------


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404),
    summary="Yoklama oturumu oluştur (admin veya dersin öğretmeni)",
    description="Oturum 'planned' durumunda oluşturulur; yoklama almak için `/start` ile başlatılmalıdır.",
)
def create_session(payload: SessionCreate, user: CurrentUser, db: DbSession):
    course = db.get(Course, payload.course_id)
    if course is None:
        raise not_found("Ders")
    if not access.can_manage_course(user, course):
        raise forbidden()
    if db.get(Classroom, payload.classroom_id) is None:
        raise not_found("Derslik")
    session = AttendanceSession(course_id=course.id, classroom_id=payload.classroom_id, created_by=user.id)
    db.add(session)
    db.flush()
    audit_service.record(
        db, user, "created", "attendance_session", session.id, f"{course.course_code} için yoklama oturumu oluşturuldu"
    )
    db.commit()
    db.refresh(session)
    return build_session_responses(db, [session])[0]


@router.get(
    "/sessions",
    response_model=list[SessionResponse],
    summary="Yoklama oturumlarını listele",
    description=(
        "Admin tüm oturumları, öğretmen kendi derslerinin oturumlarını, öğrenci kayıtlı olduğu derslerin "
        "oturumlarını görür. Tarihler yerel saat dilimine göre (varsayılan Europe/Istanbul) yorumlanır; "
        "bitiş günü dahildir. En yeni oturum önce gelir."
    ),
)
def list_sessions(
    user: CurrentUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    course_id: int | None = None,
    classroom_id: int | None = None,
    session_status: Annotated[AttendanceSessionStatus | None, Query(alias="status")] = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    statement = (
        select(AttendanceSession)
        .join(Course, Course.id == AttendanceSession.course_id)
        .options(selectinload(AttendanceSession.course), selectinload(AttendanceSession.classroom))
        .order_by(queries.session_time().desc(), AttendanceSession.id.desc())
    )
    statement = queries.apply_date_range(queries.filter_sessions(statement, user), date_from, date_to)
    if course_id is not None:
        statement = statement.where(AttendanceSession.course_id == course_id)
    if classroom_id is not None:
        statement = statement.where(AttendanceSession.classroom_id == classroom_id)
    if session_status is not None:
        statement = statement.where(AttendanceSession.status == session_status)
    return build_session_responses(db, pagination.apply(db, statement, response))


@router.get(
    "/sessions/{session_id}", response_model=SessionResponse, responses=error_responses(404), summary="Oturum detayı"
)
def get_session(session_id: int, user: CurrentUser, db: DbSession):
    return build_session_responses(db, [_get_session(db, user, session_id)])[0]


@router.post(
    "/sessions/{session_id}/start",
    response_model=SessionResponse,
    responses=error_responses(404, 409),
    summary="Oturumu başlat",
    description="Aynı ders veya derslikte açık başka bir oturum varsa 409 döner.",
)
def start_session(session_id: int, user: CurrentUser, db: DbSession):
    session = _get_session(db, user, session_id, manage=True)
    try:
        attendance_service.start_session(db, session, user)
    except AttendanceError as error:
        raise _http_error(error) from None
    return build_session_responses(db, [session])[0]


@router.post(
    "/sessions/{session_id}/end",
    response_model=SessionEndResponse,
    responses=error_responses(404, 409),
    summary="Oturumu bitir",
    description=(
        "Oturumu kapatır. `mark_absent=true` (varsayılan) ise kaydı olmayan kayıtlı öğrenciler "
        "`absent` / `system` olarak işaretlenir. Bu kayıtlar sonradan düzeltilebilir.\n\n"
        "Öğretmen onayı bekleyen yüz tanıma adayı varsa istek **409** ile reddedilir. Önce adayları "
        "onaylayın/reddedin veya `force=true` ile bitirin: bu durumda bekleyen adaylar düşer (`expired`)."
    ),
)
def end_session(session_id: int, user: CurrentUser, db: DbSession, mark_absent: bool = True, force: bool = False):
    session = _get_session(db, user, session_id, manage=True)
    # Oturum satırı kilitlenir: işlenmekte olan yüz tanıma / aday onayı işlemleri (aynı satırı kilitlerler)
    # bitene kadar beklenir; böylece onların açtığı adaylar sayılır ve bitmiş oturuma kayıt düşmez.
    recognition_service.lock_session(db, session.id)
    pending = recognition_service.count_pending(db, session.id)
    if pending and not force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{pending} aday onay bekliyor; önce onaylayın/reddedin veya force=true ile bitirin.",
        )
    expired = recognition_service.expire_pending(db, session.id, commit=False)  # end_session ile aynı işlemde
    try:
        marked = attendance_service.end_session(db, session, user, mark_absent=mark_absent)
    except AttendanceError as error:
        raise _http_error(error) from None
    base = build_session_responses(db, [session])[0]
    return SessionEndResponse(**base.model_dump(), marked_absent=marked, expired_candidates=expired)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 409),
    summary="Planlanmış oturumu sil",
    description="Yalnızca hiç başlatılmamış (planned) oturumlar silinebilir.",
)
def delete_session(session_id: int, user: CurrentUser, db: DbSession):
    session = _get_session(db, user, session_id, manage=True)
    # Oturum satırı kilitlenir ve durumu yeniden okunur: aynı anda başlatılmakta olan oturum silinmez.
    recognition_service.lock_session(db, session.id)
    if session.status != AttendanceSessionStatus.PLANNED:
        raise HTTPException(status_code=409, detail="Başlatılmış bir oturum silinemez.")
    audit_service.record(db, user, "deleted", "attendance_session", session.id, "Planlanmış yoklama oturumu silindi")
    db.delete(session)
    db.commit()


# --- Kayıtlar ----------------------------------------------------------------


@router.get(
    "/sessions/{session_id}/roster",
    response_model=list[RosterEntry],
    responses=error_responses(404),
    summary="Oturum listesi: derse kayıtlı tüm öğrenciler ve yoklama durumları",
    description="Henüz kaydı olmayan öğrencilerde `record` alanı null döner.",
)
def get_roster(session_id: int, user: CurrentUser, db: DbSession):
    session = _get_session(db, user, session_id, manage=True)
    students = db.scalars(
        select(Student)
        .join(CourseEnrollment, CourseEnrollment.student_id == Student.id)
        .where(CourseEnrollment.course_id == session.course_id)
        .order_by(Student.full_name)
    ).all()
    records = {
        r.student_id: r
        for r in db.scalars(
            select(AttendanceRecord)
            .where(AttendanceRecord.attendance_session_id == session.id)
            .options(selectinload(AttendanceRecord.student))
        )
    }
    corrections = _correction_counts(db, [r.id for r in records.values()])
    entries = [
        RosterEntry(
            student_id=s.id,
            full_name=s.full_name,
            student_number=s.student_number,
            record=RecordResponse.from_record(records[s.id], corrections.get(records[s.id].id, 0))
            if s.id in records
            else None,
        )
        for s in students
    ]
    # Kaydı olup sonradan dersten çıkarılmış öğrenciler de listede görünsün.
    enrolled_ids = {s.id for s in students}
    for student_id, record in records.items():
        if student_id not in enrolled_ids:
            entries.append(
                RosterEntry(
                    student_id=student_id,
                    full_name=record.student.full_name,
                    student_number=record.student.student_number,
                    record=RecordResponse.from_record(record, corrections.get(record.id, 0)),
                )
            )
    return entries


@router.get(
    "/sessions/{session_id}/records",
    response_model=list[RecordResponse],
    responses=error_responses(404),
    summary="Oturumun yoklama kayıtları",
)
def list_records(session_id: int, user: CurrentUser, db: DbSession):
    session = _get_session(db, user, session_id, manage=True)
    records = db.scalars(
        select(AttendanceRecord)
        .where(AttendanceRecord.attendance_session_id == session.id)
        .options(selectinload(AttendanceRecord.student))
        .order_by(AttendanceRecord.recorded_at)
    ).all()
    corrections = _correction_counts(db, [r.id for r in records])
    return [RecordResponse.from_record(r, corrections.get(r.id, 0)) for r in records]


@router.post(
    "/sessions/{session_id}/records",
    response_model=RecordCreateResponse,
    responses={
        **error_responses(400, 404, 409),
        200: {"description": "Öğrencinin bu oturumda zaten kaydı var; mevcut kayıt döndü (created=false)"},
        201: {"description": "Yeni kayıt oluşturuldu"},
    },
    status_code=status.HTTP_201_CREATED,
    summary="Manuel yoklama kaydı",
    description=(
        "Öğretmen yoklamayı elle alır. Oturum açık veya bitmiş olmalı; öğrenci derse kayıtlı olmalıdır. "
        "Öğrencinin bu oturumda zaten kaydı varsa **yeni kayıt açılmaz**: mevcut kayıt 200 ile döner. "
        "Var olan kaydın durumunu değiştirmek için `PATCH /records/{id}` kullanılır."
    ),
)
def create_record(session_id: int, payload: RecordCreate, user: CurrentUser, db: DbSession, response: Response):
    session = _get_session(db, user, session_id, manage=True)
    if db.get(Student, payload.student_id) is None:
        raise not_found("Öğrenci")
    # Oturum satırı kilitlenir: bitirme, yüz tanıma veya aday onayı sürerken beklenir ve güncel durum okunur.
    # Böylece bitirmenin "devamsız" kayıtlarıyla kilitlenme (deadlock) oluşmaz ve o anda açılan aday da görülür.
    recognition_service.lock_session(db, session.id)
    try:
        result = attendance_service.record_attendance(
            db,
            session,
            payload.student_id,
            payload.attendance_status,
            RecognitionMethod.MANUAL,
            user,
            allow_ended=True,
            commit=False,
        )
    except AttendanceError as error:
        raise _http_error(error) from None
    # Kaydı olan öğrencinin adayı beklemede kalmaz; aksi halde oturum bitirilemez (409).
    recognition_service.supersede_pending(db, session.id, payload.student_id, result.record.id, decided_by=user.id)
    db.commit()
    if not result.created:
        response.status_code = status.HTTP_200_OK
    db.refresh(result.record)
    base = RecordResponse.from_record(result.record, _correction_counts(db, [result.record.id]).get(result.record.id, 0))
    return RecordCreateResponse(**base.model_dump(), created=result.created)


@router.patch(
    "/records/{record_id}",
    response_model=RecordResponse,
    responses=error_responses(400, 404),
    summary="Yoklama kaydını düzelt",
    description="Her düzeltme önceki ve yeni durumla birlikte düzeltme geçmişine yazılır.",
)
def correct_record(record_id: int, payload: RecordUpdate, user: CurrentUser, db: DbSession):
    record = _get_record(db, user, record_id)
    try:
        attendance_service.correct_record(db, record, payload.attendance_status, payload.reason, user)
    except AttendanceError as error:
        raise _http_error(error) from None
    db.refresh(record)
    return RecordResponse.from_record(record, _correction_counts(db, [record.id]).get(record.id, 0))


@router.get(
    "/records/{record_id}/corrections",
    response_model=list[CorrectionResponse],
    responses=error_responses(404),
    summary="Kaydın düzeltme geçmişi",
)
def list_corrections(record_id: int, user: CurrentUser, db: DbSession):
    record = _get_record(db, user, record_id)
    return list(
        db.scalars(
            select(AttendanceCorrection)
            .where(AttendanceCorrection.attendance_record_id == record.id)
            .order_by(AttendanceCorrection.corrected_at, AttendanceCorrection.id)
        )
    )
