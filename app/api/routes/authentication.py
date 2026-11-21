from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import AuthContext, CurrentUser, DbSession, get_auth_context, not_found
from app.core.security import hash_password, verify_password
from app.models.user import UserSession
from app.schemas.common import error_responses
from app.schemas.user import LoginResponse, MeResponse, PasswordChange, SessionResponse
from app.services import audit_service, user_service

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

Auth = Annotated[AuthContext, Depends(get_auth_context)]


@router.post(
    "/login",
    response_model=LoginResponse,
    responses=error_responses(401),
    summary="Giriş yap",
    description=(
        "Kullanıcı adı **veya** e-posta ile giriş yapar ve JWT erişim anahtarı döndürür. "
        "Swagger'daki **Authorize** düğmesi de bu endpoint'i kullanır. "
        "Sonraki isteklerde `Authorization: Bearer <access_token>` başlığı gönderilmelidir."
    ),
)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: DbSession):
    user = user_service.authenticate(db, form.username, form.password)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kullanıcı adı/e-posta veya parola hatalı.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_at = user_service.open_session(db, user, request.headers.get("user-agent"))
    return LoginResponse(access_token=token, expires_at=expires_at, user=MeResponse.from_user(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(401), summary="Çıkış yap")
def logout(auth: Auth, db: DbSession):
    user_service.revoke_session(db, auth.session)


@router.get("/me", response_model=MeResponse, responses=error_responses(401), summary="Giriş yapan kullanıcı")
def me(user: CurrentUser):
    return MeResponse.from_user(user)


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401),
    summary="Parola değiştir",
    description="Parola değiştiğinde bu oturum dışındaki tüm oturumlar kapatılır.",
)
def change_password(payload: PasswordChange, auth: Auth, db: DbSession):
    if not verify_password(payload.current_password, auth.user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mevcut parola hatalı.")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Yeni parola eskisiyle aynı olamaz.")
    auth.user.hashed_password = hash_password(payload.new_password)
    user_service.revoke_all_sessions(db, auth.user.id, except_session_id=auth.session.id)
    audit_service.record(db, auth.user, "password_changed", "user", auth.user.id, "Parola değiştirildi")
    db.commit()


@router.get(
    "/sessions",
    response_model=list[SessionResponse],
    responses=error_responses(401),
    summary="Açık oturumlarım",
)
def list_sessions(auth: Auth, db: DbSession):
    sessions = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == auth.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
        .order_by(UserSession.created_at.desc())
    )
    return [
        SessionResponse.model_validate(s).model_copy(update={"is_current": s.id == auth.session.id})
        for s in sessions
    ]


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 404),
    summary="Bir oturumu kapat",
)
def revoke_session(session_id: str, auth: Auth, db: DbSession):
    session = db.get(UserSession, session_id)
    if session is None or session.user_id != auth.user.id:
        raise not_found("Oturum")
    user_service.revoke_session(db, session)
