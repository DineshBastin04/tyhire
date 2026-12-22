import mimetypes
import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.v1.auth import require_hr_auth
from app.db.session import get_db
from app.models.candidate import Candidate
from app.models.job import Job
from app.models.l1_screening import L1PhoneScreening
from app.models.user import User
from app.schemas.l1_screening import L1AudioUrlIn, L1PhoneScreeningOut
from app.services import storage
from app.services.l1_phone_screener import extract_audio_for_processing, process_l1_audio_screening
from app.services.l1_recording_fetch import MAX_BYTES as MAX_RECORDING_BYTES
from app.services.l1_recording_fetch import RecordingFetchError, fetch_recording

router = APIRouter(tags=["l1_screening"], dependencies=[Depends(require_hr_auth)])

_MAX_MB = MAX_RECORDING_BYTES // (1024 * 1024)
_TOO_LARGE_DETAIL = (
    f"That recording is larger than the {_MAX_MB} MB limit. Please trim or compress it, "
    "or paste a share link instead."
)


def _run_l1_screening(
    db: Session,
    candidate: Candidate,
    job: Job | None,
    uploader: User | None,
    filename: str | None,
    content: bytes,
) -> L1PhoneScreening:
    """Save a recording's bytes, run the L1 pipeline, and persist the result.

    Shared by the file-upload and paste-a-link endpoints so both produce identical screenings.
    """
    if not content:
        raise HTTPException(status_code=400, detail="The recording is empty.")

    # Save audio encrypted-at-rest via storage.py
    try:
        relative_path = storage.save_file("l1_recordings", filename or "recording.mp3", content)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save audio recording: {exc}")

    abs_path = storage.absolute_path(relative_path)

    # A Teams/Zoom meeting recording arrives as a (often large) video file — pull the audio out
    # into a compact file for processing. Plain audio uploads pass straight through. The original
    # upload is what we keep and play back; the extracted file is only a temporary working copy.
    work_path, extracted_temp = extract_audio_for_processing(abs_path)
    try:
        # Run Whisper transcription, tone analysis & structured evaluation
        analysis = process_l1_audio_screening(
            audio_path=work_path,
            job=job,
            candidate_name=candidate.full_name or candidate.email or "Candidate",
        )
    except Exception as exc:
        # Cleanup uploaded file if processing failed catastrophically
        try:
            os.remove(abs_path)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail=f"Failed to analyze L1 phone screening: {exc}")
    finally:
        # Drop the extracted working copy (the original upload stays for playback).
        if extracted_temp and work_path != abs_path and os.path.exists(work_path):
            try:
                os.remove(work_path)
            except OSError:
                pass

    screening = L1PhoneScreening(
        candidate_id=candidate.id,
        job_id=candidate.job_id,
        audio_file_path=relative_path,
        audio_duration_seconds=analysis.get("audio_duration_seconds"),
        is_stereo_split=analysis.get("is_stereo_split", False),
        transcript=analysis.get("transcript"),
        transcript_segments=analysis.get("transcript_segments", []),
        technical_score=analysis.get("technical_score"),
        communication_score=analysis.get("communication_score"),
        behavioral_score=analysis.get("behavioral_score"),
        overall_l1_score=analysis.get("overall_l1_score"),
        verdict=analysis.get("verdict", "recommend_l1"),
        call_summary=analysis.get("call_summary"),
        extracted_details=analysis.get("extracted_details", {}),
        strengths=analysis.get("strengths", []),
        red_flags=analysis.get("red_flags", []),
        next_steps=analysis.get("next_steps", []),
        voice_tone_notes=analysis.get("voice_tone_notes", {}),
        uploaded_by_user_id=uploader.id if uploader else None,
    )

    db.add(screening)
    db.commit()
    db.refresh(screening)
    screening.uploaded_by_email = uploader.email if uploader else None
    return screening


@router.post("/candidates/{candidate_id}/l1-audio", response_model=L1PhoneScreeningOut)
async def upload_l1_audio(
    candidate_id: uuid.UUID,
    file: UploadFile,
    db: Session = Depends(get_db),
    current_hr_user: dict = Depends(require_hr_auth),
):
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    job = db.get(Job, candidate.job_id) if candidate.job_id else None
    uploader = db.query(User).filter(User.id == current_hr_user["user_id"]).first()

    # Reject oversized uploads before reading the whole thing into memory. file.size is set by
    # Starlette from the multipart part; fall back to a post-read length check if it's missing.
    if file.size is not None and file.size > MAX_RECORDING_BYTES:
        raise HTTPException(status_code=413, detail=_TOO_LARGE_DETAIL)

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(content) > MAX_RECORDING_BYTES:
        raise HTTPException(status_code=413, detail=_TOO_LARGE_DETAIL)

    return _run_l1_screening(db, candidate, job, uploader, file.filename, content)


@router.post("/candidates/{candidate_id}/l1-audio-url", response_model=L1PhoneScreeningOut)
def upload_l1_audio_from_url(
    candidate_id: uuid.UUID,
    body: L1AudioUrlIn,
    db: Session = Depends(get_db),
    current_hr_user: dict = Depends(require_hr_auth),
):
    """Fetch a meeting recording from a link (OneDrive/SharePoint/Teams share link, or a direct
    media URL) and run the same screening as a file upload. See services.l1_recording_fetch for
    the link handling and its limits (it can't pass a Microsoft sign-in wall)."""
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    job = db.get(Job, candidate.job_id) if candidate.job_id else None
    uploader = db.query(User).filter(User.id == current_hr_user["user_id"]).first()

    try:
        filename, content = fetch_recording(body.url)
    except RecordingFetchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return _run_l1_screening(db, candidate, job, uploader, filename, content)


@router.get("/candidates/{candidate_id}/l1-screening", response_model=list[L1PhoneScreeningOut])
def get_candidate_l1_screenings(
    candidate_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    candidate = db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    screenings = (
        db.query(L1PhoneScreening)
        .filter(L1PhoneScreening.candidate_id == candidate_id)
        .order_by(L1PhoneScreening.created_at.desc())
        .all()
    )
    for s in screenings:
        s.uploaded_by_email = s.uploader.email if s.uploader else None
    return screenings


@router.get("/l1-screening/{screening_id}/audio")
def stream_l1_audio(
    screening_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    screening = db.get(L1PhoneScreening, screening_id)
    if not screening or not screening.audio_file_path:
        raise HTTPException(status_code=404, detail="Audio recording not found or has expired.")

    try:
        decrypted_bytes = storage.read_file(screening.audio_file_path)
    except (FileNotFoundError, OSError):
        raise HTTPException(status_code=404, detail="Audio file no longer exists on disk.")

    media_type, _ = mimetypes.guess_type(screening.audio_file_path)
    if not media_type:
        media_type = "audio/mpeg"

    return Response(
        content=decrypted_bytes,
        media_type=media_type,
        headers={"Accept-Ranges": "bytes"},
    )
