"""Tüm modeller burada içe aktarılır; böylece Base.metadata ve Alembic hepsini görür."""

from app.models.attendance import AttendanceCorrection, AttendanceRecord, AttendanceSession
from app.models.audit_log import AuditLog
from app.models.classroom import Classroom
from app.models.course import Course, CourseEnrollment, CourseSchedule
from app.models.face_enrollment import FaceEnrollment
from app.models.recognition_candidate import RecognitionCandidate
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.user import User, UserSession

__all__ = [
    "AttendanceCorrection",
    "AttendanceRecord",
    "AttendanceSession",
    "AuditLog",
    "Classroom",
    "Course",
    "CourseEnrollment",
    "CourseSchedule",
    "FaceEnrollment",
    "RecognitionCandidate",
    "Student",
    "Teacher",
    "User",
    "UserSession",
]
