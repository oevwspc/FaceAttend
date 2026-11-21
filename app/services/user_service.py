import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token, hash_password, token_expiry, verify_password
from app.models.enums import UserRole
from app.models.user import User, UserSession

logger = logging.getLogger("faceattend.users")

# Kullanıcı bulunamadığında da parola doğrulaması yapılır; böylece yanıt süresinden
# hangi kullanıcı adlarının var olduğu anlaşılamaz.
_DUMMY_HASH = hash_password("faceattend-timing-equalizer")


def find_by_login(db: Session, login: str) -> User | None:
    login = login.strip()
    return db.scalar(
        select(User).where(or_(func.lower(User.username) == login.lower(), func.lower(User.email) == login.lower()))
    )


def authenticate(db: Session, login: str, password: str) -> User | None:
    user = find_by_login(db, login)
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def open_session(db: Session, user: User, user_agent: str | None) -> tuple[str, datetime]:
    """Yeni bir oturum açar ve (erişim anahtarı, bitiş zamanı) döndürür."""
    expires_at = token_expiry()
    session = UserSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        expires_at=expires_at,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(session)
    db.commit()
    token = create_access_token(user.id, user.role.value, session.id, expires_at)
    return token, expires_at


def revoke_session(db: Session, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()


def revoke_all_sessions(db: Session, user_id: int, except_session_id: str | None = None) -> None:
    statement = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    if except_session_id:
        statement = statement.where(UserSession.id != except_session_id)
    db.execute(statement)


def ensure_first_admin(db: Session, settings: Settings) -> None:
    """Hiç yönetici yoksa ve FIRST_ADMIN_PASSWORD verilmişse ilk yönetici hesabını oluşturur."""
    if db.scalar(select(User.id).where(User.role == UserRole.ADMIN).limit(1)) is not None:
        return
    if not settings.first_admin_password:
        logger.warning(
            "Hiç yönetici hesabı yok. Oluşturmak için .env dosyasında FIRST_ADMIN_PASSWORD "
            "değerini verip uygulamayı yeniden başlatın."
        )
        return
    db.add(
        User(
            username=settings.first_admin_username,
            email=settings.first_admin_email,
            hashed_password=hash_password(settings.first_admin_password),
            role=UserRole.ADMIN,
        )
    )
    db.commit()
    logger.info("İlk yönetici hesabı oluşturuldu: %s", settings.first_admin_username)
