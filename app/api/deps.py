"""Kimlik doğrulama ve yetkilendirme bağımlılıkları."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Query, Response, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.dependencies import get_db
from app.models.enums import UserRole
from app.models.user import User, UserSession

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Oturum geçersiz veya süresi dolmuş. Lütfen tekrar giriş yapın.",
    headers={"WWW-Authenticate": "Bearer"},
)


class AuthContext:
    def __init__(self, user: User, session: UserSession):
        self.user = user
        self.session = session


def get_auth_context(db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]) -> AuthContext:
    if not token:
        raise _UNAUTHORIZED
    return authenticate_token(db, token)


def authenticate_token(db: Session, token: str) -> AuthContext:
    """JWT'yi ve sunucu tarafı oturumu doğrular (HTTP ve WebSocket ortak). Geçersizse 401 HTTPException."""
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _UNAUTHORIZED from None

    session = db.get(UserSession, payload["sid"])
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= datetime.now(UTC)
    ):
        raise _UNAUTHORIZED

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _UNAUTHORIZED
    return AuthContext(user, session)


def get_current_user(context: Annotated[AuthContext, Depends(get_auth_context)]) -> User:
    return context.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable[[User], User]:
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bu işlem için yetkiniz yok.")
        return user

    return checker


AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.TEACHER))]


class Pagination:
    def __init__(
        self,
        skip: Annotated[int, Query(ge=0, description="Atlanacak kayıt sayısı")] = 0,
        limit: Annotated[int, Query(ge=1, le=200, description="En fazla kaç kayıt dönülecek")] = 50,
    ):
        self.skip = skip
        self.limit = limit

    def apply(self, db: Session, statement, response: Response) -> list:
        """Sorguyu sayfalar ve toplam kayıt sayısını X-Total-Count başlığına yazar."""
        total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
        response.headers["X-Total-Count"] = str(total)
        return list(db.scalars(statement.offset(self.skip).limit(self.limit)).unique())


def forbidden() -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bu kayda erişim yetkiniz yok.")


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} bulunamadı.")


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
