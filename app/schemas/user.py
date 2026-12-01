from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole

PasswordField = Field(min_length=8, max_length=128)
UsernameField = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")


class UserCreate(BaseModel):
    username: str = UsernameField
    email: EmailStr
    password: str = PasswordField
    role: UserRole
    teacher_id: int | None = Field(default=None, description="Rol 'teacher' ise bağlanacak öğretmen kaydı")
    student_id: int | None = Field(default=None, description="Rol 'student' ise bağlanacak öğrenci kaydı")

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "username": "ayse.kaya",
                    "email": "ayse.kaya@example.com",
                    "password": "GucluParola123",
                    "role": "teacher",
                    "teacher_id": 1,
                }
            ]
        }
    )


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128, description="Parolayı sıfırlar")


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime
    teacher_id: int | None = None
    student_id: int | None = None

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_user(cls, user) -> "UserResponse":
        return cls(
            id=user.id,
            username=user.username,
            email=user.email,
            role=user.role,
            is_active=user.is_active,
            created_at=user.created_at,
            teacher_id=user.teacher_profile.id if user.teacher_profile else None,
            student_id=user.student_profile.id if user.student_profile else None,
        )


class MeResponse(UserResponse):
    full_name: str | None = None

    @classmethod
    def from_user(cls, user) -> "MeResponse":
        base = UserResponse.from_user(user).model_dump()
        profile = user.teacher_profile or user.student_profile
        return cls(**base, full_name=profile.full_name if profile else None)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (OAuth2 token türü adı)
    expires_at: datetime
    user: MeResponse


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = PasswordField

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"current_password": "EskiParola123", "new_password": "YeniParola456"}]}
    )


class SessionResponse(BaseModel):
    id: str
    created_at: datetime
    expires_at: datetime
    user_agent: str | None
    is_current: bool = False

    model_config = ConfigDict(from_attributes=True)
