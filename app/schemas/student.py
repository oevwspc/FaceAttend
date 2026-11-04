from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class StudentCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    student_number: str = Field(min_length=1, max_length=30)
    email: str | None = Field(default=None, max_length=150)


class StudentResponse(BaseModel):
    id: int
    full_name: str
    student_number: str
    email: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
