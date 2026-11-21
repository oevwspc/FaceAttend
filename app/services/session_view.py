"""Yoklama oturumlarını API cevabına dönüştürür (yoklama ve pano uçları ortak kullanır)."""

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceSession
from app.schemas.attendance import SessionResponse, StatusCounts
from app.services import queries


def build_session_responses(db: Session, sessions: list[AttendanceSession]) -> list[SessionResponse]:
    counts = queries.status_counts_by_session(db, [s.id for s in sessions])
    enrolled = queries.enrolled_counts(db, list({s.course_id for s in sessions}))
    return [
        SessionResponse(
            id=s.id,
            course_id=s.course_id,
            course_code=s.course.course_code,
            course_name=s.course.course_name,
            classroom_id=s.classroom_id,
            classroom_name=s.classroom.classroom_name,
            status=s.status,
            start_time=s.start_time,
            end_time=s.end_time,
            created_at=s.created_at,
            created_by=s.created_by,
            counts=StatusCounts(**counts.get(s.id, {}), enrolled=enrolled.get(s.course_id, 0)),
        )
        for s in sessions
    ]
