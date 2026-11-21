from datetime import datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, StaffUser
from app.models.attendance import AttendanceSession
from app.models.audit_log import AuditLog
from app.models.classroom import Classroom
from app.models.course import Course
from app.models.enums import AttendanceSessionStatus, UserRole
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.report import ActivityItem, DashboardResponse, Totals, TrendPoint
from app.services import access, queries, report_service
from app.services.session_view import build_session_responses

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"], responses=error_responses(401, 403))


def _count(db: DbSession, statement) -> int:
    return db.scalar(select(func.count()).select_from(statement.subquery())) or 0


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Pano istatistikleri (admin, öğretmen)",
    description=(
        "Tüm değerler veritabanından anlık hesaplanır. Admin sistem genelini, öğretmen yalnızca kendi "
        "derslerini görür. 'Bugün' ve günlük dağılım yerel saat dilimine göredir."
    ),
)
def dashboard(user: StaffUser, db: DbSession):
    is_admin = user.role == UserRole.ADMIN
    totals = Totals(
        students=_count(db, access.filter_students(select(Student.id), user)),
        teachers=_count(db, select(Teacher.id)) if is_admin else None,
        courses=_count(db, access.filter_courses(select(Course.id), user)),
        classrooms=_count(db, select(Classroom.id)),
    )

    active = db.scalars(
        queries.filter_sessions(
            select(AttendanceSession)
            .join(Course, Course.id == AttendanceSession.course_id)
            .where(AttendanceSession.status == AttendanceSessionStatus.ACTIVE)
            .options(selectinload(AttendanceSession.course), selectinload(AttendanceSession.classroom))
            .order_by(AttendanceSession.start_time.desc()),
            user,
        )
    ).all()

    today = datetime.now(queries.local_tz()).date()
    _, today_counts = report_service.summary(db, user, date_from=today, date_to=today)
    _, month_counts = report_service.summary(db, user, date_from=today - timedelta(days=29), date_to=today)
    trend = [TrendPoint(day=day, **raw) for day, raw in report_service.daily_trend(db, user, days=14)]

    activity = (
        select(AuditLog, User.username)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(10)
    )
    if not is_admin:
        activity = activity.where(AuditLog.actor_user_id == user.id)
    recent = [
        ActivityItem(
            id=log.id,
            actor=username,
            action=log.action,
            entity_type=log.entity_type,
            description=log.description,
            created_at=log.created_at,
        )
        for log, username in db.execute(activity)
    ]

    return DashboardResponse(
        totals=totals,
        active_sessions=build_session_responses(db, list(active)),
        today=today_counts,
        last_30_days=month_counts,
        trend=trend,
        recent_activity=recent,
    )
