from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ClassroomCreate(BaseModel):
    classroom_name: str = Field(min_length=1, max_length=100)
    capacity: int = Field(gt=0, le=10000)

    model_config = ConfigDict(json_schema_extra={"examples": [{"classroom_name": "B-201", "capacity": 60}]})


class ClassroomUpdate(BaseModel):
    classroom_name: str | None = Field(default=None, min_length=1, max_length=100)
    capacity: int | None = Field(default=None, gt=0, le=10000)


class ClassroomResponse(BaseModel):
    id: int
    classroom_name: str
    capacity: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
