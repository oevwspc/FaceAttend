from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

_EXAMPLE = {"full_name": "Dr. Mehmet Kaya", "email": "mehmet.kaya@example.com"}


class TeacherCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr = Field(max_length=150)

    model_config = ConfigDict(json_schema_extra={"examples": [_EXAMPLE]})


class TeacherUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = Field(default=None, max_length=150)


class TeacherResponse(BaseModel):
    id: int
    full_name: str
    email: str
    user_id: int | None
    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "examples": [{"id": 1, **_EXAMPLE, "user_id": 2, "created_at": "2026-11-21T09:00:00Z"}]
        },
    )
