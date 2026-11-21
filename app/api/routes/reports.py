from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, StaffUser, forbidden, not_found
from app.models.attendance import AttendanceRecord, AttendanceSession
from app.models.course import Course, CourseEnrollment
from app.models.student import Student
from app.schemas.common import error_responses
from app.schemas.report import CourseReport, CourseStudentRow, StudentCourseRow, StudentReport, SummaryReport
from app.services import access, queries, report_service

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"], responses=error_responses(401, 403))

DATE_HELP = "Tarihler yerel saat dilimine göre (varsayılan Europe/Istanbul) yorumlanır; bitiş günü dahildir."


def _check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="Başlangıç tarihi bitiş tarihinden sonra olamaz.")


@router.get(
    "/summary",
    response_model=SummaryReport,
    responses=error_responses(400),
    summary="Genel yoklama özeti",
    description=f"Kullanıcının görebildiği kayıtlar üzerinden hesaplanır. {DATE_HELP}",
)
def summary(
    user: CurrentUser,
    db: DbSession,
    course_id: int | None = None,
    student_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    _check_range(date_from, date_to)
    session_count, counts = report_service.summary(
        db, user, course_id=course_id, student_id=student_id, date_from=date_from, date_to=date_to
    )
    return SummaryReport(session_count=session_count, counts=counts)


@router.get(
    "/courses/{course_id}",
    response_model=CourseReport,
    responses=error_responses(400, 404),
    summary="Ders raporu: öğrenci bazında katılım (admin veya dersin öğretmeni)",
    description=DATE_HELP,
)
def course_report(
    course_id: int, user: StaffUser, db: DbSession, date_from: date | None = None, date_to: date | None = None
):
    _check_range(date_from, date_to)
    course = db.get(Course, course_id)
    if course is None:
        raise not_found("Ders")
    if not access.can_manage_course(user, course):
        raise forbidden()

    records = report_service.filtered_records(user, course_id=course_id, date_from=date_from, date_to=date_to)
    per_student = report_service.counts_by(db, records, AttendanceRecord.student_id)
    # Derse kayıtlı tüm öğrenciler + kaydı olup dersten çıkarılmış öğrenciler
    student_ids = set(
        db.scalars(select(CourseEnrollment.student_id).where(CourseEnrollment.course_id == course_id))
    ) | {key[0] for key in per_student}
    students = db.scalars(select(Student).where(Student.id.in_(student_ids)).order_by(Student.full_name)).all()

    total: dict[str, int] = {}
    for raw in per_student.values():
        for status, count in raw.items():
            total[status] = total.get(status, 0) + count
    return CourseReport(
        course_id=course.id,
        course_code=course.course_code,
        course_name=course.course_name,
        session_count=report_service.ended_session_count(db, course_id, date_from, date_to),
        counts=report_service.make_counts(total),
        students=[
            CourseStudentRow(
                student_id=s.id,
                full_name=s.full_name,
                student_number=s.student_number,
                counts=report_service.make_counts(per_student.get((s.id,), {})),
            )
            for s in students
        ],
    )


@router.get(
    "/students/{student_id}",
    response_model=StudentReport,
    responses=error_responses(400, 404),
    summary="Öğrenci raporu: ders bazında katılım",
    description=f"Öğrenci yalnızca kendi raporunu, öğretmen yalnızca kendi derslerindeki kayıtları görür. {DATE_HELP}",
)
def student_report(
    student_id: int, user: CurrentUser, db: DbSession, date_from: date | None = None, date_to: date | None = None
):
    _check_range(date_from, date_to)
    student = db.get(Student, student_id)
    if student is None:
        raise not_found("Öğrenci")
    if not access.can_view_student(db, user, student_id):
        raise forbidden()

    records = report_service.filtered_records(user, student_id=student_id, date_from=date_from, date_to=date_to)
    per_course = report_service.counts_by(db, records, AttendanceSession.course_id)
    enrolled_courses = access.filter_courses(
        select(Course).join(CourseEnrollment, CourseEnrollment.course_id == Course.id).where(
            CourseEnrollment.student_id == student_id
        ),
        user,
    )
    course_ids = {c.id for c in db.scalars(enrolled_courses)} | {key[0] for key in per_course}
    courses = db.scalars(select(Course).where(Course.id.in_(course_ids)).order_by(Course.course_code)).all()

    total: dict[str, int] = {}
    for raw in per_course.values():
        for status, count in raw.items():
            total[status] = total.get(status, 0) + count
    return StudentReport(
        student_id=student.id,
        full_name=student.full_name,
        student_number=student.student_number,
        counts=report_service.make_counts(total),
        courses=[
            StudentCourseRow(
                course_id=c.id,
                course_code=c.course_code,
                course_name=c.course_name,
                counts=report_service.make_counts(per_course.get((c.id,), {})),
            )
            for c in courses
        ],
    )


@router.get(
    "/export.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "Noktalı virgülle ayrılmış, UTF-8 (BOM'lu) CSV"},
               **error_responses(400)},
    summary="Yoklama kayıtlarını CSV olarak indir",
    description=(
        "Excel'de doğrudan açılabilmesi için ayırıcı `;`, kodlama UTF-8 (BOM'lu). Kullanıcının görebildiği kayıtlar "
        f"dışa aktarılır. Formül enjeksiyonuna karşı `=`, `+`, `-`, `@` ile başlayan hücreler metne çevrilir. {DATE_HELP}"
    ),
)
def export_csv(
    user: CurrentUser,
    db: DbSession,
    course_id: int | None = None,
    student_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    _check_range(date_from, date_to)
    content = report_service.export_csv(
        db, user, course_id=course_id, student_id=student_id, date_from=date_from, date_to=date_to
    )
    stamp = datetime.now(queries.local_tz()).strftime("%Y%m%d-%H%M")
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="faceattend-yoklama-{stamp}.csv"'},
    )
