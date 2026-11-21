"""Rapor hesaplamaları. Tüm sayılar doğrudan veritabanından hesaplanır."""

import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceRecord, AttendanceSession
from app.models.classroom import Classroom
from app.models.course import Course
from app.models.enums import AttendanceSessionStatus
from app.models.student import Student
from app.models.user import User
from app.schemas.report import Counts
from app.services import queries


def make_counts(raw: dict[str, int]) -> Counts:
    total = sum(raw.values())
    return Counts(**raw, total=total, attendance_rate=queries.attendance_rate(raw))


def filtered_records(
    user: User,
    course_id: int | None = None,
    student_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select:
    statement = queries.apply_date_range(queries.visible_records(user), date_from, date_to)
    if course_id is not None:
        statement = statement.where(AttendanceSession.course_id == course_id)
    if student_id is not None:
        statement = statement.where(AttendanceRecord.student_id == student_id)
    return statement


def counts_by(db: Session, statement: Select, *group_columns) -> dict[tuple, dict[str, int]]:
    """Kayıtları verilen sütunlara ve duruma göre gruplayıp sayar."""
    grouped = statement.with_only_columns(*group_columns, AttendanceRecord.attendance_status, func.count()).group_by(
        *group_columns, AttendanceRecord.attendance_status
    )
    result: dict[tuple, dict[str, int]] = defaultdict(dict)
    for row in db.execute(grouped):
        *keys, status, count = row
        result[tuple(keys)][status.value] = count
    return result


def summary(db: Session, user: User, **filters) -> tuple[int, Counts]:
    statement = filtered_records(user, **filters)
    raw = counts_by(db, statement).get((), {})
    session_count = db.scalar(
        statement.with_only_columns(func.count(func.distinct(AttendanceRecord.attendance_session_id)))
    )
    return session_count or 0, make_counts(raw)


def ended_session_count(db: Session, course_id: int, date_from: date | None, date_to: date | None) -> int:
    statement = select(func.count()).select_from(AttendanceSession).where(
        AttendanceSession.course_id == course_id, AttendanceSession.status == AttendanceSessionStatus.ENDED
    )
    return db.scalar(queries.apply_date_range(statement, date_from, date_to)) or 0


def daily_trend(db: Session, user: User, days: int = 14) -> list[tuple[date, dict[str, int]]]:
    today = datetime.now(queries.local_tz()).date()
    first = today - timedelta(days=days - 1)
    local_day = func.date(func.timezone(queries.local_tz().key, queries.session_time()))
    grouped = counts_by(db, filtered_records(user, date_from=first, date_to=today), local_day)
    return [(first + timedelta(days=i), grouped.get((first + timedelta(days=i),), {})) for i in range(days)]


# --- CSV ---------------------------------------------------------------------

CSV_HEADER = [
    "Oturum tarihi",
    "Ders kodu",
    "Ders adı",
    "Derslik",
    "Öğrenci no",
    "Ad soyad",
    "Durum",
    "Yöntem",
    "Kayıt zamanı",
]
STATUS_LABELS = {"present": "Var", "late": "Geç", "absent": "Yok", "excused": "Mazeretli"}
METHOD_LABELS = {"face": "Yüz tanıma", "manual": "Manuel", "system": "Otomatik (oturum sonu)"}


def _safe_cell(value) -> str:
    """CSV formül enjeksiyonunu önler: =, +, -, @ ile başlayan hücreler metin olarak işaretlenir."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(db: Session, user: User, **filters) -> str:
    tz = queries.local_tz()
    statement = (
        filtered_records(user, **filters)
        .join(Student, Student.id == AttendanceRecord.student_id)
        .join(Classroom, Classroom.id == AttendanceSession.classroom_id)
        .with_only_columns(
            queries.session_time(),
            Course.course_code,
            Course.course_name,
            Classroom.classroom_name,
            Student.student_number,
            Student.full_name,
            AttendanceRecord.attendance_status,
            AttendanceRecord.recognition_method,
            AttendanceRecord.recorded_at,
        )
        .order_by(queries.session_time(), Course.course_code, Student.full_name)
    )
    buffer = io.StringIO()
    # Türkçe Excel ayırıcı olarak ";" bekler; BOM, Türkçe karakterlerin doğru görünmesini sağlar.
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for session_at, code, name, room, number, full_name, status, method, recorded_at in db.execute(statement):
        writer.writerow(
            [
                _safe_cell(session_at.astimezone(tz).strftime("%Y-%m-%d %H:%M") if session_at else ""),
                _safe_cell(code),
                _safe_cell(name),
                _safe_cell(room),
                _safe_cell(number),
                _safe_cell(full_name),
                STATUS_LABELS[status.value],
                METHOD_LABELS[method.value],
                recorded_at.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"),
            ]
        )
    return "﻿" + buffer.getvalue()
