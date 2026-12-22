import asyncio
import contextlib
import logging
import os

import bcrypt
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from app.api.v1 import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.db.session import Base, SessionLocal, engine
from app import models  # noqa: F401 - ensures models are registered on Base before create_all
from app.models.user import User
from app.services.retention import purge_expired_identity_media

logger = logging.getLogger(__name__)

setup_logging()

app = FastAPI(title="TyHire")

os.makedirs(settings.storage_root, exist_ok=True)
# No public static file mount — every file (ID photos, recordings) is served through an
# authenticated, decrypting proxy endpoint instead (see /interviews/{id}/media/*). The old
# public /media mount had zero access control: anyone who knew or guessed a storage path
# could download it with no login at all.

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Required by authlib's OAuth login flow (api/v1/oauth.py) to stash transient state/nonce
# across the redirect to Google/Microsoft and back — a completely separate cookie from our
# own stateless hr_session cookie (services/auth_session.py), not a replacement for it.
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret)

app.include_router(api_router, prefix="/api/v1")


_retention_task: asyncio.Task | None = None


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    
    # Dynamic database column migrations for existing PostgreSQL / SQLite databases
    from sqlalchemy import text
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS qa_evaluations JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS job_title VARCHAR;"))
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS interview_ai_evaluation JSONB;"))
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS live_transcript_snapshot JSONB;"))
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS last_candidate_activity_at TIMESTAMPTZ;"))
            conn.execute(text("ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS finalized_reason VARCHAR;"))
            conn.execute(text("ALTER TABLE identity_checks ADD COLUMN IF NOT EXISTS voice_enrollment_path VARCHAR;"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'voice_mismatch'"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'ai_extension_detected'"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'teleprompter_reading'"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'proctoring_tamper_detected'"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'screen_share_never'"))
            conn.execute(text("ALTER TYPE signaltype ADD VALUE IF NOT EXISTS 'sustained_downward_gaze'"))
            # Integer -> double so a minimum of 1.5 years can be stored. Widening only:
            # every existing whole-number threshold survives the cast unchanged.
            conn.execute(text(
                "ALTER TABLE jobs ALTER COLUMN min_years_experience TYPE DOUBLE PRECISION"
            ))
            
            # Phase 1 & 3 Job and Candidate columns
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS weight_communication FLOAT DEFAULT 0.0;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS core_skills JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS secondary_skills JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS irrelevant_skills JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_campus_drive BOOLEAN DEFAULT FALSE;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS campus_min_cgpa FLOAT;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS campus_allowed_batches JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS campus_allowed_branches JSONB DEFAULT '[]'::jsonb;"))
            conn.execute(text("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS campus_max_backlogs INTEGER;"))
            
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS technical_score FLOAT;"))
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS communication_score FLOAT;"))
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS skills_breakdown JSONB;"))
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS profession_fit JSONB;"))
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS campus_metadata JSONB;"))
            conn.execute(text("ALTER TABLE candidates ADD COLUMN IF NOT EXISTS experience_analysis JSONB;"))

            # L1 phone screening: Behaviour score (conduct/attitude + soft-skills/fit) added
            # alongside the existing technical (project depth) and communication scores.
            conn.execute(text("ALTER TABLE l1_phone_screenings ADD COLUMN IF NOT EXISTS behavioral_score FLOAT;"))
    except Exception as exc:
        logger.debug("PostgreSQL startup migration notice: %s", exc)

    # SQLite fallback column check
    db = SessionLocal()
    sqlite_cols = [
        ("interview_sessions", "qa_evaluations", "JSON DEFAULT '[]'"),
        ("interview_sessions", "job_title", "VARCHAR"),
        ("interview_sessions", "live_transcript_snapshot", "JSON"),
        ("interview_sessions", "last_candidate_activity_at", "TIMESTAMP"),
        ("interview_sessions", "finalized_reason", "VARCHAR"),
        ("identity_checks", "voice_enrollment_path", "VARCHAR"),
        ("jobs", "weight_communication", "FLOAT DEFAULT 0.0"),
        ("jobs", "core_skills", "JSON DEFAULT '[]'"),
        ("jobs", "secondary_skills", "JSON DEFAULT '[]'"),
        ("jobs", "irrelevant_skills", "JSON DEFAULT '[]'"),
        ("jobs", "is_campus_drive", "BOOLEAN DEFAULT 0"),
        ("jobs", "campus_min_cgpa", "FLOAT"),
        ("jobs", "campus_allowed_batches", "JSON DEFAULT '[]'"),
        ("jobs", "campus_allowed_branches", "JSON DEFAULT '[]'"),
        ("jobs", "campus_max_backlogs", "INTEGER"),
        ("candidates", "technical_score", "FLOAT"),
        ("candidates", "communication_score", "FLOAT"),
        ("candidates", "skills_breakdown", "JSON"),
        ("candidates", "profession_fit", "JSON"),
        ("candidates", "campus_metadata", "JSON"),
        ("candidates", "experience_analysis", "JSON"),
        ("l1_phone_screenings", "behavioral_score", "FLOAT"),
    ]
    for table, col, col_type in sqlite_cols:
        try:
            db.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type};"))
            db.commit()
        except Exception:
            pass
    db.close()

    _bootstrap_initial_admin()


@app.on_event("startup")
async def _start_retention_sweeper():
    """Enforces the identity-media retention window automatically, so retention doesn't
    silently depend on someone remembering to POST /interviews/cleanup-expired-media. Runs
    in-process on the single uvicorn worker; disable via RETENTION_SWEEP_ENABLED and use the
    standalone job (app.jobs.run_retention_sweep) under external cron for multi-worker setups.
    Registered after on_startup, so create_all has already run before the first sweep."""
    if not settings.retention_sweep_enabled:
        return
    global _retention_task
    _retention_task = asyncio.create_task(_retention_sweep_loop())


async def _retention_sweep_loop():
    interval_seconds = max(1, settings.retention_sweep_interval_hours) * 3600
    while True:
        try:
            # Sync SQLAlchemy/psycopg2 work — off the event loop so it can't block requests.
            await run_in_threadpool(_run_retention_sweep_once)
        except Exception:  # noqa: BLE001 - a failed cycle must never kill the recurring loop
            logger.exception("retention sweep cycle failed")
        await asyncio.sleep(interval_seconds)


def _run_retention_sweep_once():
    from app.services.retention import purge_expired_l1_recordings
    db = SessionLocal()
    try:
        purge_expired_identity_media(db)
        purge_expired_l1_recordings(db)
    finally:
        db.close()


@app.on_event("shutdown")
async def _stop_retention_sweeper():
    if _retention_task is not None:
        _retention_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _retention_task


_abandonment_task: asyncio.Task | None = None


@app.on_event("startup")
async def _start_abandonment_sweeper():
    """Finalizes + scores interviews that were abandoned mid-call — the candidate's laptop died (or
    browser closed) so their page never POSTed /complete, leaving the session stuck in_progress with
    an unprocessed partial recording. Without this, those interviews are never scored (the blank
    "—" scorecard). Runs in-process on the single uvicorn worker, same model as the retention
    sweeper above; disable via INTERVIEW_ABANDON_SWEEP_ENABLED. Registered after on_startup so the
    new columns exist before the first sweep."""
    if not settings.interview_abandon_sweep_enabled:
        return
    global _abandonment_task
    _abandonment_task = asyncio.create_task(_abandonment_sweep_loop())


async def _abandonment_sweep_loop():
    interval_seconds = max(10, settings.interview_abandon_sweep_interval_seconds)
    while True:
        try:
            await run_in_threadpool(_run_abandonment_sweep_once)
        except Exception:  # noqa: BLE001 - a failed cycle must never kill the recurring loop
            logger.exception("abandonment sweep cycle failed")
        await asyncio.sleep(interval_seconds)


def _run_abandonment_sweep_once():
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func

    from app.api.v1.interviews import (
        _finalize_session_core,
        _persist_live_snapshot,
        _process_recordings_and_save,
    )
    from app.models.interview import InterviewSession, SessionStatus

    cutoff = datetime.now(timezone.utc) - timedelta(
        minutes=max(1, settings.interview_abandon_after_minutes)
    )
    db = SessionLocal()
    try:
        stale = (
            db.query(InterviewSession)
            .filter(InterviewSession.status == SessionStatus.in_progress)
            .filter(
                func.coalesce(
                    InterviewSession.last_candidate_activity_at,
                    InterviewSession.created_at,
                )
                < cutoff
            )
            .all()
        )
        for session in stale:
            # Only sweep sessions that actually have something to score.
            if not (session.recording_file_path or session.live_transcript_snapshot):
                continue
            try:
                # Flush the latest live buffer (separate DB session) then re-read it here.
                _persist_live_snapshot(str(session.id), force=True)
                db.refresh(session)
                if _finalize_session_core(session, db, reason="auto_timeout"):
                    # Called directly (not via BackgroundTasks) — we're already off the event
                    # loop in a threadpool worker, and it opens its own DB session.
                    _process_recordings_and_save(session.id)
                logger.info("Abandonment watchdog finalized session %s", session.id)
            except Exception:  # noqa: BLE001 - one bad session must not stop the sweep
                logger.exception("Abandonment finalize failed for session %s", session.id)
    finally:
        db.close()


@app.on_event("shutdown")
async def _stop_abandonment_sweeper():
    if _abandonment_task is not None:
        _abandonment_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _abandonment_task


def _bootstrap_initial_admin():
    """Creates the very first HR user from env vars if no users exist yet — there's no
    signup flow, so without this a fresh database has no way to log in and create one."""
    if not settings.initial_admin_email or not settings.initial_admin_password:
        return

    db = SessionLocal()
    try:
        if db.query(User).first() is not None:
            return
        db.add(User(
            email=settings.initial_admin_email.strip().lower(),
            password_hash=bcrypt.hashpw(
                settings.initial_admin_password.encode(), bcrypt.gensalt()
            ).decode(),
            display_name="Admin",
            is_admin=True,
        ))
        db.commit()
    finally:
        db.close()


@app.get("/health")
def health():
    return {"status": "ok"}
