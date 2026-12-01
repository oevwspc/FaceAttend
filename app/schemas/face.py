from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CandidateStatus, FaceEnrollmentStatus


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


class CandidateStudent(BaseModel):
    id: int
    student_number: str
    full_name: str

    model_config = ConfigDict(from_attributes=True)


class CandidateResponse(BaseModel):
    """Öğretmen onayı bekleyen (veya karara bağlanmış) sınır puanlı eşleşme. Görüntü içermez.

    `similarity` kosinüs benzerliğidir; olasılık değildir.
    """

    id: int
    attendance_session_id: int
    student: CandidateStudent
    similarity: float
    status: CandidateStatus
    detected_at: datetime
    last_seen_at: datetime
    seen_count: int
    decided_by: int | None
    decided_at: datetime | None
    attendance_record_id: int | None

    model_config = ConfigDict(from_attributes=True)
