from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.user import User


def record(
    db: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: int | None,
    description: str,
) -> None:
    """İşlem günlüğüne kayıt ekler. Çağıran taraf commit eder; böylece işlem ve günlük birlikte kaydedilir.

    Açıklamaya parola, anahtar veya biyometrik veri yazılmamalıdır.
    """
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            description=description[:255],
        )
    )
