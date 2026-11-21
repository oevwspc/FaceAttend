from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.attendance import SessionResponse


class Counts(BaseModel):
    present: int = 0
    late: int = 0
    absent: int = 0
    excused: int = 0
    total: int = 0
    attendance_rate: float | None = Field(
        default=None,
        description="(present + late) / (present + late + absent). Mazeretli (excused) kayıtlar hesaba katılmaz.",
    )


class SummaryReport(BaseModel):
    session_count: int
    counts: Counts


class CourseStudentRow(BaseModel):
    student_id: int
    full_name: str
    student_number: str
    counts: Counts


class CourseReport(BaseModel):
    course_id: int
    course_code: str
    course_name: str
    session_count: int = Field(description="Tarih aralığındaki bitmiş oturum sayısı")
    counts: Counts
    students: list[CourseStudentRow]


class StudentCourseRow(BaseModel):
    course_id: int
    course_code: str
    course_name: str
    counts: Counts


class StudentReport(BaseModel):
    student_id: int
    full_name: str
    student_number: str
    counts: Counts
    courses: list[StudentCourseRow]


class Totals(BaseModel):
    students: int
    teachers: int | None = Field(description="Öğretmen görünümünde null")
    courses: int
    classrooms: int


class TrendPoint(BaseModel):
    day: date
    present: int = 0
    late: int = 0
    absent: int = 0
    excused: int = 0


class ActivityItem(BaseModel):
    id: int
    actor: str | None
    action: str
    entity_type: str
    description: str
    created_at: datetime


class DashboardResponse(BaseModel):
    totals: Totals
    active_sessions: list[SessionResponse]
    today: Counts
    last_30_days: Counts
    trend: list[TrendPoint] = Field(description="Son 14 günün günlük yoklama dağılımı (yerel saat)")
    recent_activity: list[ActivityItem]
