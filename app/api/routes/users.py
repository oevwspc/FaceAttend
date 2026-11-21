from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession, Pagination, conflict, not_found
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.student import Student
from app.models.teacher import Teacher
from app.models.user import User
from app.schemas.common import error_responses
from app.schemas.user import UserCreate, UserResponse, UserUpdate
from app.services import audit_service, user_service

router = APIRouter(prefix="/api/v1/users", tags=["Users"], responses=error_responses(401, 403))


@router.get("", response_model=list[UserResponse], summary="Kullanıcıları listele (admin)")
def list_users(
    admin: AdminUser,
    db: DbSession,
    response: Response,
    pagination: Annotated[Pagination, Depends()],
    search: str | None = None,
    role: UserRole | None = None,
):
    statement = select(User).order_by(User.id)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(User.username.ilike(pattern), User.email.ilike(pattern)))
    if role:
        statement = statement.where(User.role == role)
    return [UserResponse.from_user(u) for u in pagination.apply(db, statement, response)]


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 404, 409),
    summary="Kullanıcı oluştur (admin)",
    description=(
        "Öğretmen veya öğrenci hesabı açarken ilgili profil `teacher_id` / `student_id` ile bağlanır. "
        "Bir profil yalnızca tek bir hesaba bağlanabilir."
    ),
)
def create_user(payload: UserCreate, admin: AdminUser, db: DbSession):
    profile = _resolve_profile(db, payload)
    user = User(
        username=payload.username,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    try:
        db.flush()
        if profile is not None:
            if profile.user_id is not None:
                raise conflict("Bu profil zaten bir kullanıcı hesabına bağlı.")
            profile.user_id = user.id
        audit_service.record(db, admin, "created", "user", user.id, f"Kullanıcı oluşturuldu: {user.username}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Bu kullanıcı adı veya e-posta zaten kayıtlı.") from None
    except HTTPException:
        db.rollback()
        raise
    db.refresh(user)
    return UserResponse.from_user(user)


def _resolve_profile(db: DbSession, payload: UserCreate) -> Teacher | Student | None:
    if payload.teacher_id is not None and payload.role != UserRole.TEACHER:
        raise HTTPException(status_code=400, detail="teacher_id yalnızca 'teacher' rolü için verilebilir.")
    if payload.student_id is not None and payload.role != UserRole.STUDENT:
        raise HTTPException(status_code=400, detail="student_id yalnızca 'student' rolü için verilebilir.")
    if payload.teacher_id is not None:
        return db.get(Teacher, payload.teacher_id) or _raise(not_found("Öğretmen"))
    if payload.student_id is not None:
        return db.get(Student, payload.student_id) or _raise(not_found("Öğrenci"))
    return None


def _raise(error: HTTPException):
    raise error


@router.get("/{user_id}", response_model=UserResponse, responses=error_responses(404), summary="Kullanıcı detayı")
def get_user(user_id: int, admin: AdminUser, db: DbSession):
    user = db.get(User, user_id) or _raise(not_found("Kullanıcı"))
    return UserResponse.from_user(user)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    responses=error_responses(400, 404, 409),
    summary="Kullanıcıyı güncelle (admin)",
    description="Hesap pasifleştirildiğinde veya parola sıfırlandığında kullanıcının tüm oturumları kapatılır.",
)
def update_user(user_id: int, payload: UserUpdate, admin: AdminUser, db: DbSession):
    user = db.get(User, user_id) or _raise(not_found("Kullanıcı"))
    changes = payload.model_dump(exclude_unset=True)
    if user.id == admin.id and changes.get("is_active") is False:
        raise HTTPException(status_code=400, detail="Kendi hesabınızı pasifleştiremezsiniz.")
    if "email" in changes and changes["email"] is not None:
        user.email = changes["email"]
    if changes.get("is_active") is not None:
        user.is_active = changes["is_active"]
        if not user.is_active:
            user_service.revoke_all_sessions(db, user.id)
    if changes.get("password"):
        user.hashed_password = hash_password(changes["password"])
        user_service.revoke_all_sessions(db, user.id)
    audit_service.record(db, admin, "updated", "user", user.id, f"Kullanıcı güncellendi: {user.username}")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("Bu e-posta zaten kayıtlı.") from None
    db.refresh(user)
    return UserResponse.from_user(user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 404),
    summary="Kullanıcıyı sil (admin)",
    description="Bağlı öğretmen/öğrenci profili silinmez; yalnızca hesap bağlantısı kaldırılır.",
)
def delete_user(user_id: int, admin: AdminUser, db: DbSession):
    user = db.get(User, user_id) or _raise(not_found("Kullanıcı"))
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Kendi hesabınızı silemezsiniz.")
    audit_service.record(db, admin, "deleted", "user", user.id, f"Kullanıcı silindi: {user.username}")
    db.delete(user)
    db.commit()
