"""Yoklama ve raporlarda ortak kullanılan sorgu yardımcıları."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.attendance import AttendanceRecord, AttendanceSession
from app.models.course import Course, CourseEnrollment
from app.models.enums import AttendanceStatus, UserRole
from app.models.user import User
from app.services import access


def local_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def local_day_bounds(day_from: date | None, day_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Yerel saatle [gün başı, ertesi gün başı) aralığını UTC'ye çevirir. Bitiş günü dahildir."""
    tz = local_tz()
    start = datetime.combine(day_from, time.min, tzinfo=tz) if day_from else None
    end = datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=tz) if day_to else None
    return start, end


def session_time():
    """Oturumun tarihi: başladıysa başlangıç, başlamadıysa oluşturulma zamanı."""
    return func.coalesce(AttendanceSession.start_time, AttendanceSession.created_at)


def filter_sessions(statement: Select, user: User) -> Select:
    """Oturumları kullanıcının görebildiği derslerle sınırlar (sorguda Course birleştirilmiş olmalı)."""
    return access.filter_courses(statement, user)


def apply_date_range(statement: Select, date_from: date | None, date_to: date | None) -> Select:
    start, end = local_day_bounds(date_from, date_to)
    if start is not None:
        statement = statement.where(session_time() >= start)
    if end is not None:
        statement = statement.where(session_time() < end)
    return statement


def status_counts_by_session(db: Session, session_ids: list[int]) -> dict[int, dict[str, int]]:
    if not session_ids:
        return {}
    rows = db.execute(
        select(AttendanceRecord.attendance_session_id, AttendanceRecord.attendance_status, func.count())
        .where(AttendanceRecord.attendance_session_id.in_(session_ids))
        .group_by(AttendanceRecord.attendance_session_id, AttendanceRecord.attendance_status)
    )
    result: dict[int, dict[str, int]] = {sid: {} for sid in session_ids}
    for session_id, status, count in rows:
        result[session_id][status.value] = count
    return result


def enrolled_counts(db: Session, course_ids: list[int]) -> dict[int, int]:
    if not course_ids:
        return {}
    rows = db.execute(
        select(CourseEnrollment.course_id, func.count())
        .where(CourseEnrollment.course_id.in_(course_ids))
        .group_by(CourseEnrollment.course_id)
    )
    return dict(rows.all())


def attendance_rate(counts: dict[str, int]) -> float | None:
    """Katılım oranı = (present + late) / (present + late + absent).

    'excused' (mazeretli) kayıtlar paydaya katılmaz. Hesaplanacak kayıt yoksa None.
    """
    attended = counts.get(AttendanceStatus.PRESENT.value, 0) + counts.get(AttendanceStatus.LATE.value, 0)
    denominator = attended + counts.get(AttendanceStatus.ABSENT.value, 0)
    return round(attended / denominator, 4) if denominator else None


def visible_records(user: User) -> Select:
    """Kullanıcının görebileceği yoklama kayıtları (oturum ve ders birleştirilmiş)."""
    statement = (
        select(AttendanceRecord)
        .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.attendance_session_id)
        .join(Course, Course.id == AttendanceSession.course_id)
    )
    if user.role == UserRole.STUDENT:
        return statement.where(AttendanceRecord.student_id == access.student_id_of(user))
    return access.filter_courses(statement, user)
