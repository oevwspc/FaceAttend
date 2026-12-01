from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import FaceEnrollmentStatus


class FaceEnrollmentCreate(BaseModel):
    consent_confirmed: Literal[True] = Field(
        description="Öğrencinin biyometrik veri işlenmesine açık rıza verdiğinin beyanı. `true` olmalıdır."
    )

    model_config = ConfigDict(json_schema_extra={"examples": [{"consent_confirmed": True}]})


class FaceEnrollmentResponse(BaseModel):
    """Yüz kaydı durumu. Şifreli veya çözülmüş yüz temsili bu cevapta asla yer almaz."""

    student_id: int
    enrollment_status: FaceEnrollmentStatus
    sample_count: int
    embedding_model: str | None
    consent_given_at: datetime | None
    consent_recorded_by: int | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
