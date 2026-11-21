from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.teacher import TeacherResponse


class CourseCreate(BaseModel):
    course_name: str = Field(min_length=2, max_length=150)
    course_code: str = Field(min_length=2, max_length=30)
    teacher_id: int | None = None

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"course_name": "Bilgisayar Ağları", "course_code": "BIL301", "teacher_id": 1}]
        }
    )


class CourseUpdate(BaseModel):
    course_name: str | None = Field(default=None, min_length=2, max_length=150)
    course_code: str | None = Field(default=None, min_length=2, max_length=30)
    teacher_id: int | None = Field(default=None, description="Öğretmen atar; atamayı kaldırmak için null gönderin")


class CourseResponse(BaseModel):
    id: int
    course_name: str
    course_code: str
    teacher_id: int | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CourseDetailResponse(CourseResponse):
    teacher: TeacherResponse | None
    student_count: int


class EnrollStudentsRequest(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=500)

    model_config = ConfigDict(json_schema_extra={"examples": [{"student_ids": [1, 2, 3]}]})


class EnrollStudentsResponse(BaseModel):
    enrolled: list[int]
    already_enrolled: list[int]


class ScheduleCreate(BaseModel):
    classroom_id: int
    weekday: int = Field(ge=0, le=6, description="0 = Pazartesi, 6 = Pazar")
    start_time: time
    end_time: time

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"classroom_id": 1, "weekday": 0, "start_time": "09:00", "end_time": "10:50"}]
        }
    )

    @model_validator(mode="after")
    def _check_order(self) -> "ScheduleCreate":
        if self.end_time <= self.start_time:
            raise ValueError("Bitiş saati başlangıç saatinden sonra olmalıdır.")
        return self


class ScheduleResponse(BaseModel):
    id: int
    course_id: int
    classroom_id: int
    weekday: int
    start_time: time
    end_time: time

    model_config = ConfigDict(from_attributes=True)
