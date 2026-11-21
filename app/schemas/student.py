from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

_EXAMPLE = {"full_name": "Ayşe Yılmaz", "student_number": "2026001", "email": "ayse.yilmaz@example.com"}


class StudentCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    student_number: str = Field(min_length=1, max_length=30)
    email: EmailStr | None = Field(default=None, max_length=150)

    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE]})


class StudentUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    student_number: str | None = Field(default=None, min_length=1, max_length=30)
    email: EmailStr | None = Field(default=None, max_length=150)

    model_config = ConfigDict(json_schema_extra={"examples": [{"full_name": "Ayşe Yılmaz Demir"}]})


class StudentResponse(BaseModel):
    """Öğrenci bilgisi. Biyometrik veri (yüz temsili) bu cevapta asla yer almaz."""

    id: int
    full_name: str
    student_number: str
    email: str | None
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={"examples": [{"id": 1, **_EXAMPLE, "created_at": "2026-11-21T09:00:00Z"}]},
    )
