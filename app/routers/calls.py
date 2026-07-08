import uuid

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, BackgroundTasks
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db, AsyncSessionLocal
from app.models.db_models import User, Call, Transcript, Rubric, CallScore
from app.services.cloudinary_service import upload_call_recording, upload_call_recording_from_url
from app.services.transcription import transcribe_call
from app.services.scoring import score_call, DEFAULT_RUBRIC_SECTIONS

router = APIRouter(prefix="/calls", tags=["calls"])


async def _process_transcription(call_id: uuid.UUID):
    """Background task: transcribe + diarize, then chain into scoring."""
    async with AsyncSessionLocal() as db:
        call = await db.get(Call, call_id)
        if call is None:
            return

        call.status = "transcribing"
        await db.commit()

        try:
            result = await transcribe_call(call.cloudinary_url)

            transcript = Transcript(
                call_id=call.id,
                segments=result["segments"],
                full_text=result["full_text"],
                speaker_map={},  # filled in by scoring step below
            )
            db.add(transcript)
            call.status = "transcribed"
            await db.commit()
            await db.refresh(transcript)

        except Exception as exc:
            call.status = "failed"
            call.error_message = str(exc)
            await db.commit()
            return

    # Scoring runs as a separate DB session/step so a scoring failure doesn't
    # roll back a perfectly good transcript.
    await _process_scoring(call_id)


async def _process_scoring(call_id: uuid.UUID):
    async with AsyncSessionLocal() as db:
        call = await db.get(Call, call_id)
        if call is None:
            return

        result = await db.execute(select(Transcript).where(Transcript.call_id == call_id))
        transcript = result.scalar_one_or_none()
        if transcript is None:
            return

        rubric_sections = DEFAULT_RUBRIC_SECTIONS
        if call.rubric_id:
            rubric = await db.get(Rubric, call.rubric_id)
            if rubric:
                rubric_sections = rubric.sections

        call.status = "scoring"
        await db.commit()

        try:
            scored = await score_call(transcript.segments, rubric_sections)

            transcript.speaker_map = scored["speaker_roles"]

            call_score = CallScore(
                call_id=call.id,
                overall_score=scored["overall_score"],
                section_scores=scored["section_scores"],
                objections=scored["objections"],
                talk_time_ratio=scored["talk_time_ratio"],
                crm_summary=scored["crm_summary"],
                deal_risk=scored["deal_risk"],
                next_steps=scored["next_steps"],
            )
            db.add(call_score)
            call.status = "scored"
            await db.commit()

        except Exception as exc:
            call.status = "failed"
            call.error_message = f"Scoring failed: {exc}"
            await db.commit()


async def _create_call_record(
    db: AsyncSession,
    user: User,
    upload_result: dict,
    title: str,
    rep_name: str | None,
    prospect_name: str | None,
    rubric_id: str | None,
) -> Call:
    call = Call(
        user_id=user.id,
        rubric_id=uuid.UUID(rubric_id) if rubric_id else None,
        title=title,
        rep_name=rep_name,
        prospect_name=prospect_name,
        cloudinary_public_id=upload_result["public_id"],
        cloudinary_url=upload_result["url"],
        duration_seconds=upload_result.get("duration"),
        status="uploaded",
    )
    db.add(call)
    await db.commit()
    await db.refresh(call)
    return call


@router.post("/upload")
async def upload_call(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(...),
    rep_name: str | None = Form(None),
    prospect_name: str | None = Form(None),
    rubric_id: str | None = Form(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload a call recording as a raw file (multipart)."""
    if file.content_type not in (
        "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4",
        "video/mp4", "video/quicktime", "audio/webm",
    ):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {file.content_type}")

    upload_result = await upload_call_recording(file, str(current_user.id))
    call = await _create_call_record(
        db, current_user, upload_result, title, rep_name, prospect_name, rubric_id
    )

    background_tasks.add_task(_process_transcription, call.id)

    return {
        "call_id": str(call.id),
        "status": call.status,
        "message": "Upload complete. Transcription started in the background.",
    }


class UploadUrlRequest(BaseModel):
    recording_url: HttpUrl
    title: str
    rep_name: str | None = None
    prospect_name: str | None = None
    rubric_id: str | None = None


@router.post("/upload-url")
async def upload_call_from_url(
    payload: UploadUrlRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a call recording by remote URL — e.g. a Zoom cloud-recording link,
    a Gong/Chorus export URL, a Google Drive/S3 direct-download link, etc.
    Cloudinary fetches the file server-side, so nothing is streamed through
    our own backend.

    Note: the URL must be a direct, publicly (or signed-URL) accessible link
    to the audio/video file itself — not a page that requires login to view
    (e.g. a Zoom share page behind SSO won't work; use the cloud recording's
    direct download link instead).
    """
    try:
        upload_result = await upload_call_recording_from_url(
            str(payload.recording_url), str(current_user.id)
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not fetch recording from URL: {exc}",
        )

    call = await _create_call_record(
        db, current_user, upload_result,
        payload.title, payload.rep_name, payload.prospect_name, payload.rubric_id,
    )

    background_tasks.add_task(_process_transcription, call.id)

    return {
        "call_id": str(call.id),
        "status": call.status,
        "message": "Recording fetched and uploaded. Transcription started in the background.",
    }


@router.get("/{call_id}")
async def get_call(
    call_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    call = await db.get(Call, call_id)
    if call is None or call.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Call not found")

    result = await db.execute(select(Transcript).where(Transcript.call_id == call_id))
    transcript = result.scalar_one_or_none()

    score_result = await db.execute(select(CallScore).where(CallScore.call_id == call_id))
    score = score_result.scalar_one_or_none()

    return {
        "id": str(call.id),
        "title": call.title,
        "status": call.status,
        "error_message": call.error_message,
        "cloudinary_url": call.cloudinary_url,
        "duration_seconds": call.duration_seconds,
        "transcript": {
            "segments": transcript.segments,
            "full_text": transcript.full_text,
            "speaker_map": transcript.speaker_map,
        } if transcript else None,
        "score": {
            "overall_score": score.overall_score,
            "section_scores": score.section_scores,
            "objections": score.objections,
            "talk_time_ratio": score.talk_time_ratio,
            "crm_summary": score.crm_summary,
            "deal_risk": score.deal_risk,
            "next_steps": score.next_steps,
        } if score else None,
    }


@router.post("/{call_id}/rescore")
async def rescore_call(
    call_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Re-run scoring only (e.g. after a transient Gemini failure, or after
    changing which rubric is attached to the call) without re-transcribing."""
    call = await db.get(Call, call_id)
    if call is None or call.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Call not found")

    if call.status not in ("transcribed", "scored", "failed"):
        raise HTTPException(status_code=400, detail=f"Call is not ready to score (status: {call.status})")

    background_tasks.add_task(_process_scoring, call_id)
    return {"call_id": str(call.id), "message": "Rescoring started."}


@router.get("")
async def list_calls(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Call).where(Call.user_id == current_user.id).order_by(Call.created_at.desc())
    )
    calls = result.scalars().all()
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "status": c.status,
            "created_at": c.created_at.isoformat(),
        }
        for c in calls
    ]
