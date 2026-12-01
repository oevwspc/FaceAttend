from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession, forbidden, not_found
from app.models.attendance import AttendanceSession
from app.models.enums import CandidateStatus
from app.models.recognition_candidate import RecognitionCandidate
from app.schemas.common import error_responses
from app.schemas.face import CandidateResponse
from app.services import access, recognition_service
from app.services.recognition_service import CandidateError

router = APIRouter(
    prefix="/api/v1/attendance/sessions/{session_id}/candidates",
    tags=["Recognition Review"],
    responses=error_responses(401, 403, 404),
)


def _session(db: DbSession, user: CurrentUser, session_id: int) -> AttendanceSession:
    session = db.get(AttendanceSession, session_id)
    if session is None:
        raise not_found("Yoklama oturumu")
    if not access.can_manage_course(user, session.course):
        raise forbidden()
    return session


def _candidate(db: DbSession, session_id: int, candidate_id: int) -> RecognitionCandidate:
    candidate = db.get(RecognitionCandidate, candidate_id)
    if candidate is None or candidate.attendance_session_id != session_id:
        raise not_found("Aday")
    return candidate


def _error(error: CandidateError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=error.message)


@router.get(
    "",
    response_model=list[CandidateResponse],
    summary="Oturumun inceleme adaylarını listele (admin veya dersin öğretmeni)",
)
def list_candidates(
    session_id: int,
    user: CurrentUser,
    db: DbSession,
    status_filter: Annotated[CandidateStatus | None, Query(alias="status")] = CandidateStatus.PENDING,
):
    _session(db, user, session_id)
    statement = (
        select(RecognitionCandidate)
        .options(selectinload(RecognitionCandidate.student))
        .where(RecognitionCandidate.attendance_session_id == session_id)
        .order_by(RecognitionCandidate.detected_at)
    )
    if status_filter is not None:
        statement = statement.where(RecognitionCandidate.status == status_filter)
    return list(db.scalars(statement))


@router.get("/{candidate_id}", response_model=CandidateResponse, summary="Aday ayrıntısı")
def get_candidate(session_id: int, candidate_id: int, user: CurrentUser, db: DbSession):
    _session(db, user, session_id)
    return _candidate(db, session_id, candidate_id)


@router.post(
    "/{candidate_id}/approve",
    response_model=CandidateResponse,
    responses=error_responses(409),
    summary="Adayı onayla ve yoklamayı yaz",
    description=(
        "Aday hâlâ bekliyorsa, yüz kaydı aktifse, öğrenci derse kayıtlıysa ve oturum açıksa yoklama "
        "`face` yöntemiyle, onaylayan öğretmen `reviewed_by` olarak yazılır. Geç kalma, adayın ilk "
        "görüldüğü zamana göre hesaplanır. Öğrencinin zaten kaydı varsa aday `superseded` olur."
    ),
)
def approve(session_id: int, candidate_id: int, user: CurrentUser, db: DbSession):
    _session(db, user, session_id)
    _candidate(db, session_id, candidate_id)
    try:
        return recognition_service.approve_candidate(db, candidate_id, user)
    except CandidateError as error:
        raise _error(error) from None


@router.post(
    "/{candidate_id}/reject",
    response_model=CandidateResponse,
    responses=error_responses(409),
    summary="Adayı reddet",
)
def reject(session_id: int, candidate_id: int, user: CurrentUser, db: DbSession):
    _session(db, user, session_id)
    _candidate(db, session_id, candidate_id)
    try:
        return recognition_service.reject_candidate(db, candidate_id, user)
    except CandidateError as error:
        raise _error(error) from None
