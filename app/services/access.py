"""Rol bazlı görünürlük kuralları.

- Admin: her şeyi görür.
- Öğretmen: yalnızca kendisine atanmış dersleri ve bu derslere kayıtlı öğrencileri görür.
- Öğrenci: yalnızca kendi profilini ve kayıtlı olduğu dersleri görür.
"""

from sqlalchemy import ColumnElement, Select, exists, false, select
from sqlalchemy.orm import Session

from app.models.course import Course, CourseEnrollment
from app.models.enums import UserRole
from app.models.student import Student
from app.models.user import User


def teacher_id_of(user: User) -> int | None:
    return user.teacher_profile.id if user.teacher_profile else None


def student_id_of(user: User) -> int | None:
    return user.student_profile.id if user.student_profile else None


def _taught_by(user: User) -> ColumnElement[bool]:
    """Ders bu öğretmene mi atanmış? Öğretmen profili olmayan hesap hiçbir dersle eşleşmez.

    Profil yokken `teacher_id == None` karşılaştırması `IS NULL` üretir ve öğretmeni atanmamış tüm dersleri açar.
    """
    teacher_id = teacher_id_of(user)
    return false() if teacher_id is None else Course.teacher_id == teacher_id


def filter_courses(statement: Select, user: User) -> Select:
    if user.role == UserRole.ADMIN:
        return statement
    if user.role == UserRole.TEACHER:
        return statement.where(_taught_by(user))
    # IN alt sorgusu kullanılır: dış sorgu bu tablolarla zaten birleştirilmiş olsa da doğru çalışır.
    return statement.where(
        Course.id.in_(select(CourseEnrollment.course_id).where(CourseEnrollment.student_id == student_id_of(user)))
    )


def can_view_course(db: Session, user: User, course: Course) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    if user.role == UserRole.TEACHER:
        return course.teacher_id is not None and course.teacher_id == teacher_id_of(user)
    student_id = student_id_of(user)
    return student_id is not None and db.scalar(
        select(
            exists().where(CourseEnrollment.course_id == course.id, CourseEnrollment.student_id == student_id)
        )
    )


def can_manage_course(user: User, course: Course) -> bool:
    """Ders üzerinde işlem (yoklama, öğrenci listesi) yapabilir mi?"""
    if user.role == UserRole.ADMIN:
        return True
    return user.role == UserRole.TEACHER and course.teacher_id is not None and course.teacher_id == teacher_id_of(user)


def filter_students(statement: Select, user: User) -> Select:
    if user.role == UserRole.ADMIN:
        return statement
    if user.role == UserRole.TEACHER:
        return statement.where(
            Student.id.in_(
                select(CourseEnrollment.student_id)
                .join(Course, Course.id == CourseEnrollment.course_id)
                .where(_taught_by(user))
            )
        )
    return statement.where(Student.id == student_id_of(user))


def can_view_student(db: Session, user: User, student_id: int) -> bool:
    statement = filter_students(select(Student.id).where(Student.id == student_id), user)
    return db.scalar(statement) is not None
