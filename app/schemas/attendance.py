from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AttendanceSessionStatus, AttendanceStatus, RecognitionMethod


class SessionCreate(BaseModel):
    course_id: int
    classroom_id: int

    model_config = ConfigDict(json_schema_extra={"examples": [{"course_id": 1, "classroom_id": 1}]})


class StatusCounts(BaseModel):
    present: int = 0
    late: int = 0
    absent: int = 0
    excused: int = 0
    enrolled: int = Field(0, description="Derse kayıtlı öğrenci sayısı")


class SessionResponse(BaseModel):
    id: int
    course_id: int
    course_code: str
    course_name: str
    classroom_id: int
    classroom_name: str
    status: AttendanceSessionStatus
    start_time: datetime | None
    end_time: datetime | None
    created_at: datetime
    created_by: int | None
    counts: StatusCounts


class SessionEndResponse(SessionResponse):
    marked_absent: int = Field(description="Oturum kapanırken otomatik 'absent' işaretlenen öğrenci sayısı")
    expired_candidates: int = Field(
        default=0, description="force=true ile bitirilirken karara bağlanmadan düşen yüz tanıma adayı sayısı"
    )


class RecordCreate(BaseModel):
    student_id: int
    attendance_status: AttendanceStatus = AttendanceStatus.PRESENT

    model_config = ConfigDict(json_schema_extra={"examples": [{"student_id": 1, "attendance_status": "present"}]})


class RecordUpdate(BaseModel):
    attendance_status: AttendanceStatus
    reason: str | None = Field(default=None, max_length=500, description="Düzeltme gerekçesi (geçmişe yazılır)")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"attendance_status": "excused", "reason": "Sağlık raporu getirdi"}]}
    )


class RecordResponse(BaseModel):
    id: int
    attendance_session_id: int
    student_id: int
    student_full_name: str
    student_number: str
    attendance_status: AttendanceStatus
    recognition_method: RecognitionMethod
    confidence: float | None
    recorded_at: datetime
    reviewed_by: int | None
    correction_count: int = 0

    @classmethod
    def from_record(cls, record, correction_count: int = 0) -> "RecordResponse":
        return cls(
            id=record.id,
            attendance_session_id=record.attendance_session_id,
            student_id=record.student_id,
            student_full_name=record.student.full_name,
            student_number=record.student.student_number,
            attendance_status=record.attendance_status,
            recognition_method=record.recognition_method,
            confidence=record.confidence,
            recorded_at=record.recorded_at,
            reviewed_by=record.reviewed_by,
            correction_count=correction_count,
        )


class RecordCreateResponse(RecordResponse):
    created: bool = Field(description="False ise öğrencinin bu oturumda zaten kaydı vardı; yeni kayıt açılmadı")


class RosterEntry(BaseModel):
    student_id: int
    full_name: str
    student_number: str
    record: RecordResponse | None


class CorrectionResponse(BaseModel):
    id: int
    attendance_record_id: int
    previous_status: AttendanceStatus
    new_status: AttendanceStatus
    reason: str | None
    corrected_by: int | None
    corrected_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StudentAttendanceItem(BaseModel):
    record_id: int
    attendance_session_id: int
    course_id: int
    course_code: str
    course_name: str
    session_date: datetime | None
    attendance_status: AttendanceStatus
    recognition_method: RecognitionMethod
    recorded_at: datetime
