# TyHire — Technical Handoff

### For the engineering team continuing the work

This document is an onboarding + continuation brief: enough to get a new engineer
productive and to show where the work stands and what to pick up next.

> **The living source of truth is `PROJECT_NOTES.md`** at the repo root. It carries the
> full architecture reference and an atomic, dated **change log** of every change. Keep that
> change log updated on every change (one entry: what / why / files / verification). This
> handoff summarises and points into it; when the two disagree, `PROJECT_NOTES.md` wins.

<PAGEBREAK>

## 1. What TyHire is

An AI-assisted hiring platform (Tychons Solution Pvt Ltd), in two halves:

1. **Resume screening (ATS)** — upload resumes (single, or campus ZIP/CSV bulk),
   auto-parse, dedupe, apply hard knockout rules, AI-score against a job, and bucket
   candidates into **approved / review / declined**. Includes an **L1 HR phone-screening**
   flow (upload a call recording or Teams/Zoom video → transcript + scored evaluation).
2. **Proctored interviews** — browser-to-browser video interviews with identity
   verification, screen share, in-browser proctoring signals, live AI answer evaluation for
   the interviewer, and a post-interview consolidated scorecard.

**Design rule stated throughout the code:** AI "soft" signals (facial affect, voice tone,
integrity flags, identity match, geolocation) are **human-review aids, never automated
pass/fail**. Nothing auto-rejects a candidate; everything is fused server-side and surfaced
to a human reviewer, with anti-bias caveats in the prompts.

![The recruiter dashboard — the HR-facing home screen, served from `GET /api/v1/dashboard/summary`.](figures/fig_dashboard.png)

## 2. Architecture & stack

```
Frontend (Next.js 16, Turbopack)  --HTTPS/WS-->  Backend (FastAPI, uvicorn)
   |  browser-to-browser WebRTC media (P2P, coturn TURN fallback)   |
candidate <--- coturn (TURN relay) ---> interviewer          PostgreSQL 16 (JSONB)
```

- **Frontend:** Next.js **16.2.12** (App Router, Turbopack), React 19, Tailwind v4,
  `@mediapipe/tasks-vision` (in-browser face/gaze), optional LiveKit client.
- **Backend:** **FastAPI** (Python **3.11** in Docker), SQLAlchemy 2, Pydantic 2. Heavy AI
  use via the **OpenAI** API. Media processing via **ffmpeg/ffprobe**.
- **Database:** **PostgreSQL 16** (JSONB-heavy). SQLite fallback exists in code.
- **Realtime:** hand-rolled **WebRTC** (RTCPeerConnection + WebSocket signaling, perfect
  negotiation) *or* **LiveKit** if the session carries a LiveKit token/URL. **coturn** is
  the TURN relay fallback.
- **Infra:** `docker-compose.yml` runs **postgres + coturn + backend + frontend**.

### Repository layout

```
tyhire/
├─ backend/
│  ├─ app/
│  │  ├─ api/v1/        # routers: auth, oauth, jobs, candidates, interviews,
│  │  │                 #          signaling, live_transcribe, l1_screening,
│  │  │                 #          dashboard, comparison, settings
│  │  ├─ core/          # config.py (settings/env), logging.py
│  │  ├─ db/            # session.py (engine, SessionLocal, Base, get_db)
│  │  ├─ models/        # SQLAlchemy models
│  │  ├─ schemas/       # Pydantic request/response schemas
│  │  ├─ services/      # business logic (see §6)
│  │  ├─ jobs/          # standalone cron entrypoints (retention, encryption backfill)
│  │  └─ main.py        # app setup, middleware, startup (create_all + ad-hoc
│  │                    #   migrations + admin bootstrap), retention sweeper
│  ├─ Dockerfile        # python:3.11-slim + ffmpeg
│  └─ requirements.txt
├─ frontend/            # Next.js app (src/app pages, src/components, src/lib)
├─ desktop-probe/       # probe.js — optional desktop monitor a job can require
├─ docs/                # HR-facing docs + these handoff documents
├─ docker-compose.yml
├─ .env                 # root — used by docker compose (gitignored)
└─ PROJECT_NOTES.md     # living reference + change log
```

<PAGEBREAK>

## 3. Running it locally

All Docker — this is the working path on the Windows dev host. From the repo root with
**Docker Desktop running**:

```bash
docker compose up -d
```

| Service | Container | Host port |
|---|---|---|
| Frontend | `tyhire-frontend-1` | **3000** |
| Backend | `tyhire-backend-1` (Python 3.11) | **8000** (API docs at `/docs`) |
| Postgres | `tyhire-postgres-1` (16-alpine) | **5442** |
| coturn | `tyhire-coturn-1` | 3478 + **40000-40040/udp** |

- App: **http://localhost:3000**. On the seeded dev DB the admin login is
  `admin@tyhire.local` / `admin1234` (set via `INITIAL_ADMIN_*`).
- Stop: `docker compose down` (keeps DB volume `tyhire_pgdata`). Add `-v` to wipe the DB.
- Logs: `docker compose logs -f backend`.
- Health check: `GET /health` → `{"status":"ok"}` (public, unprefixed).

![The backend's interactive API documentation (Swagger UI) at `http://localhost:8000/docs` — every route grouped by router.](figures/fig_api_docs.png)

### Local-dev gotchas (read these before debugging phantom issues)

- **Backend only runs in Docker.** The host's Python 3.13 cannot build the pinned
  `numpy==1.26.4` / `scikit-learn==1.5.1` (no 3.13 wheels). The image uses Python **3.11**.
- **OpenAI key goes in the ROOT `.env`**, not `backend/.env`. Docker compose lets a
  shell/OS env var **override** the `.env` file — a stale user-level `OPENAI_API_KEY` once
  shadowed it and caused 401s. After editing the key, recreate the backend:
  `docker compose up -d --force-recreate backend` — a plain `restart` does **not** re-read
  `.env`.
- **Schema changes require a DB reset.** Migrations are ad-hoc (no Alembic) and
  `create_all` never adds columns to existing tables, so pulling model changes onto a reused
  volume can leave missing columns → 500s (`UndefinedColumn`). Fix:
  `docker compose down -v && docker compose up -d` (wipes local data, rebuilds schema,
  re-seeds admin).
- **CSS hot-reload is unreliable on this host.** Turbopack's file watcher does not reliably
  see `globals.css` changes over the Windows bind mount — a CSS edit may serve a stale
  chunk with no error. Fix: `docker compose restart frontend`, then hit a page. (`.tsx`
  changes do reflect, since server components re-read from disk.)
- **Windows coturn port fix (local, uncommitted):** Windows reserves UDP `49152-49251`, so
  coturn's default relay range fails to bind. `docker-compose.yml` is locally edited to
  `40000-40040`. Kept uncommitted so `beta` stays in sync with upstream; a reasonable
  upstream PR candidate.

<PAGEBREAK>

## 4. Authentication model

Three completely separate schemes:

| Who | Mechanism | Detail |
|---|---|---|
| **HR users** | Signed session cookie `hr_session` | Stateless HMAC-SHA256 (`SESSION_SECRET`), 7-day TTL, httponly, samesite=lax, **secure=False (dev)**. Re-checked against the DB each request, so a deactivated user loses access immediately. |
| **Candidate** | Header `X-Interview-Token` = `session.join_token` | Constant-time compare; mutating endpoints reject a `completed` session with 409. |
| **Interviewer** | Header `X-Interviewer-Token` = `session.interviewer_join_token` | Separate secret from the candidate's. |

Dependencies: `require_hr_auth`, `require_admin`, the two token validators, plus
`require_interviewer_or_hr` (accepts the interviewer token OR the HR cookie). Login uses
bcrypt with a constant-time dummy-hash path (anti-enumeration). **Google/Microsoft OAuth**
only logs in an already-existing active HR user (never self-registers).

## 5. Data model (PostgreSQL, key tables)

All routers mount under `/api/v1`. JSONB is used heavily.

- **users** — email (unique), bcrypt hash, is_active, is_admin.
- **jobs** — title, jd_text, required_skills; enums `JobLevel`, `WorkMode`; knockout rules;
  triage thresholds (approve 75 / decline 40); scoring weights; skill relevancy
  (`core/secondary/irrelevant_skills`); campus fields; `require_desktop_probe`; archived.
- **candidates** — job_id (FK), resume path, parsed_profile (JSON), scores
  (fit/technical/communication + breakdowns), manual_score_adjustment, enum
  `Bucket{approved,review,declined}` (`override_bucket` HR override wins), source, archived.
- **interview_sessions** — three secret tokens; enum `SessionStatus`; candidate +
  interviewer recordings/transcripts; analyses (qa_analysis, voice_tone, facial_affect,
  sentiment_trend, qa_evaluations, `interview_ai_evaluation`, `live_transcript_snapshot`);
  integrity_score, finalized_reason, job_title.
- **identity_checks**, **signal_events** (~19 `SignalType`s), **integrity_flags**,
  **sentiment_samples**.
- **l1_phone_screenings** — `candidate_id` (**ON DELETE CASCADE**), audio path (encrypted),
  transcript, scores (technical/communication/overall_l1), verdict, call_summary,
  extracted_details, strengths/red_flags/next_steps.
- **bulk_upload_batches**, **audit_logs** (`actor` = "system" | "hr:<email>"; detached,
  never destroyed on hard deletes).

### Startup (`app/main.py`)

- `Base.metadata.create_all()` (creates missing **tables** only — never missing columns).
- Ad-hoc runtime migrations: raw `ALTER TABLE … ADD COLUMN IF NOT EXISTS` (PG + SQLite
  fallback). **No Alembic.** Failures are swallowed (logged at debug) — this is the source
  of the "reset the DB after schema changes" rule.
- Admin bootstrap from `INITIAL_ADMIN_*` iff the users table is empty.
- Async retention sweeper loop (assumes single worker).

<PAGEBREAK>

## 6. Backend services map (`app/services/`)

**AI plumbing:** `openai_client.call_tool(system, user_content, tool)` forces one OpenAI
function-tool call, returns parsed JSON, raises typed `OpenAIToolError`. Deterministic by
default (temp 0, fixed seed).

**ATS pipeline:** `text_extract` (PDF/DOCX + OCR fallback) → `resume_parser` → `dedupe`
(email/phone/rapidfuzz name) → `knockout` (pure rule filters incl. campus) → `scoring`
(OpenAI sub-scores, **deterministic weighted total** for auditability, **PII redacted
before scoring**) → `triage` (bucket). Plus `keyword_stuffing`, `fit_report` (candidate
PDF via fpdf2), `jd_suggestion` (JD draft **and** paste-a-JD `extract_job_fields`),
`question_generator`, `candidate_comparison`.

**Interview media:** `audio_extract` (ffmpeg → 16kHz WAV, loudnorm), `video_extract`,
`transcription` (Whisper, auto-chunks >24MB, noise/hallucination filtering),
`transcript_merge`, `facial_analysis` (OpenAI vision), `voice_tone` (`gpt-audio`),
`voice_verification` (`gpt-4o-audio-preview` — **⚠️ fails open**), `identity_check`
(degrades to uncertain+review).

**Integrity:** `integrity` (rule-based signal fusion + optional IsolationForest anomaly
layer, `HAS_ML` flag), `geolocation` (offline MaxMind), `sentiment_aggregate`.

**Live/call:** `video_provider` (ICE servers), `livekit_service`, `answer_evaluator` (live
answer scoring + follow-ups, question & free-form modes), `qa_verification`,
`realtime_transcribe` (streaming live transcription via OpenAI realtime,
`gpt-live-transcribe`).

**Interview scoring:** `interview_scorer` — the v1 two-pass algorithm. Model extracts
per-question evidence only; all arithmetic (Knowledge/Articulation aggregation, mismatch
flags, confidence, routing) is **code-computed** in the service for auditability. Every
threshold is in `config.py` as `interview_score_*`.

**L1 + campus:** `l1_phone_screener` (ffprobe → Whisper → gpt-audio → structured eval; now
also extracts audio from video uploads), `campus_screening` (ZIP/CSV bulk, async
orchestrator with a concurrency semaphore).

**Reporting:** `consolidated_report` (scorecard dict + PDF with Decision Summary).

**Storage/retention:** `storage` (local disk, opt-in Fernet encryption, segment-aware
recording concat, path-traversal guard), `storage_backfill`, `retention`, `auth_session`,
`smtp_settings` (Gmail SMTP + Microsoft Graph send, Fernet-encrypted secrets).

**Dependency requirements:** an **OpenAI key** is needed for every AI feature; **ffmpeg /
ffprobe** on PATH for all audio/video + storage concat. Optional: numpy+scikit-learn
(integrity ML), geoip2+`.mmdb` (location), cryptography (encryption), authlib (LiveKit /
OAuth).

<PAGEBREAK>

## 7. Frontend structure (`frontend/src`)

> **Important: this is NOT the Next.js you know.** `frontend/AGENTS.md` flags that this
> version has breaking changes — read the relevant guide in `node_modules/next/dist/docs/`
> before writing Next.js-specific code. Plain React/state edits are fine.

**API layer (`lib/api.ts`):** `BASE_URL` = `NEXT_PUBLIC_API_BASE_URL` ??
`http://localhost:8000/api/v1`. Thin fetch wrapper, all requests `credentials:"include"`;
401 → redirect `/login`. Throws a typed `ApiError` (`{message, status}`). Candidate /
interviewer calls send the `X-Interview-Token` / `X-Interviewer-Token` header.

**Pages (`app/`):** `/` landing · `/login` · `/dashboard` · `/jobs` · `/jobs/new` ·
`/jobs/[jobId]` (pipeline board) · `/jobs/[jobId]/compare` · `/candidates/[candidateId]` ·
`/interviews/new` · `/interview/[token]` (candidate) · `/interview/interviewer/[token]`
(interviewer cockpit) · `/review` · `/review/[sessionId]` · `/settings/users` ·
`/settings/email`.

**Components:** `JobForm` (create/edit, paste-a-JD, AI JD draft, eligibility preview,
weights, strictness presets) · `SiteHeader` · `Dialog` (promise-based confirm/prompt/toast)
· `WebRTCRoom` (LiveKit or raw RTCPeerConnection + perfect negotiation) ·
`CampusBulkUploader` · `L1AudioUploader` (audio + video) · `ScoreBar` (reusable
color-banded 0–100 bar) · `LiveTranscriptFeed` · `EyeTrackingOverlay`.

**lib:** `types.ts` · `faceDetection.ts` (MediaPipe) · `eyeGazeTracker.ts` ·
`extensionDetection.ts` · `integrityLabel.ts` / `scoreLabel.ts` (bands) ·
`useLiveSpeech.ts` + `useRealtimeTranscribe.ts` (live STT).

**WebRTC flow:** candidate state machine `loading → consent → identity → screenshare →
starting → ready → interview → completed`; records 5s chunks, samples sentiment every 60s,
streams live transcript, batches integrity signals every 3s. Interviewer polls live
signals (3s) / sentiment (8s) / transcript (2.5s), runs debounced live answer evaluation,
and loads the consolidated scorecard on end-call.

**In-browser integrity signals (`SignalType`, ~19 kinds):** `tab_switch`, `window_blur`,
`copy_paste`, `fullscreen_exit`, `devtools_open`, `ai_extension_detected`,
`external_display_detected`, `virtual_camera`, `second_face`, `gaze_off_screen`,
`excessive_motion`, `second_voice`, `voice_mismatch`, `teleprompter_reading`,
`location_mismatch`, and more. Raw video never leaves the browser; MediaPipe signals are
streak-gated so single bad frames don't flag.

<PAGEBREAK>

## 8. Configuration / env vars (`app/core/config.py`)

Pydantic `BaseSettings`; env var names are the UPPERCASE field names. Key ones:

| Var | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | postgres…/hr_tool | DB connection |
| `OPENAI_API_KEY` | `""` | Empty disables all AI features |
| `OPENAI_MODEL` | `gpt-4o` | Default chat/vision model (voice models hardcoded separately) |
| `SESSION_SECRET` | **required** | Signs HR cookie + OAuth state |
| `TURN_SECRET` | **required** | HMAC for coturn creds; must match coturn |
| `STORAGE_ROOT` | `../storage` | Local file storage root |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | JSON array, not CSV |
| `INITIAL_ADMIN_EMAIL` / `_PASSWORD` | `None` | Bootstrap first admin iff users empty |
| `STORAGE_ENCRYPTION_KEY` | `None` | Fernet key; opt-in; **loss = permanent data loss** |
| `IDENTITY_MEDIA_RETENTION_DAYS` | `90` | Purge window for ID media + L1 audio |
| `GOOGLE_*` / `MICROSOFT_*` | `None` | OAuth SSO (existing users only) |
| `LIVEKIT_URL` / `_API_KEY` / `_API_SECRET` | `None` | Optional LiveKit transport |

Plus many `interview_score_*` tunables (gate thresholds, articulation weight `wA`=0.10,
ASR multiplier, flag thresholds, routing cutoffs) and the live-transcription /
abandon-watchdog settings.

## 9. Recent work (last ~2 months)

Full detail is in the `PROJECT_NOTES.md` change log; the headline items a new engineer
should know are already built and shipped on `beta`:

- **Interview scoring v1** — auditable two-pass (Knowledge / Articulation) algorithm with
  false-positive / false-negative flags, confidence, and advisory routing. All math is
  code-computed, not model-emitted.
- **Instant streaming live transcription** — WebSocket relay to OpenAI realtime
  (`gpt-live-transcribe`), word-by-word; chunk pipeline kept as automatic fallback.
- **Answer-driven follow-ups** + interviewer "ask my own question" with live scoring.
- **Crash-resilient finalization** — durable live-transcript snapshot, interviewer-triggered
  finalize, and an auto-watchdog for abandoned sessions.
- **Configurable email sending** — Gmail SMTP + Microsoft Graph, Fernet-encrypted secrets,
  per-account test connection.
- **API security + validation** — split over-exposing response schemas, added authorization
  to interview endpoints, bounded request payloads (see §10 for the remaining gap).
- **"Cheating Risk"** relabel (inverted: 0 clean / 100 flagged) across all surfaces, plus
  integrity-score calibration so honest interviews stop flooring at 0.
- **Job form improvements** — paste-a-JD autofill, live "who gets auto-declined" preview,
  slimmed skills (4 → 2 fields), context-aware JD generation.
- **Live answer-performance bar** on the interviewer panel (v1: accuracy only; the
  `ScoreBar` component).
- **L1 phone screener accepts Teams/Zoom video** (auto audio-extraction before the
  existing pipeline).

<PAGEBREAK>

## 10. Known issues / risks / tech debt

From the codebase review in `PROJECT_NOTES.md` §10. Verify in code before relying on any
single point — a few are analysis-flagged.

1. **Unauthenticated interview endpoints.** A batch of `/interviews/{id}/…` endpoints were
   hardened in the 2026-11-28 security pass (authorization added to 9 of them). **Confirm
   the current state** of any remaining report/eval/send endpoints before exposing the API
   publicly — anyone who guesses a session UUID could otherwise read data or trigger LLM
   calls.
2. **`voice_verification` fails open** — returns `match=True` on any error, silently
   bypassing the anti-impersonation check. (Contrast `identity_check`, which degrades to
   uncertain + human review.)
3. **Login cookie `secure=False`** (hardcoded for localhost) — must be flipped for HTTPS
   prod.
4. **Ad-hoc DDL migrations in `on_startup`** with swallowed exceptions — no Alembic; schema
   drift / silent migration failures possible. Adopting Alembic is the clean fix.
5. **In-memory, single-process state** — WebRTC signaling registry, live-transcript
   buffers, suggested-questions cache, and the retention/abandon sweepers all assume one
   worker/replica. Multi-worker deploys will break these.
6. **No org/owner access-control boundary** — every HR user sees every job and candidate
   (jobs have no owner column). A real authz boundary is a separate, larger piece of work.
7. **Encryption key loss = permanent unrecoverability** of all encrypted media
   (documented; back up `STORAGE_ENCRYPTION_KEY`).
8. **Minor flagged items to verify:** `L1Verdict` enum has a duplicate value aliasing
   (`recommend_l2 = "recommend_l1"`; low impact — DB column is a plain String); a possible
   missing `typing.Any` import in `candidates.py`'s `import_campus_csv_roster`.

## 11. Testing & verification discipline

- **Backend:** `python -m pytest tests -q` **inside the backend container**, against a
  dedicated `tyhire_test` DB with OpenAI mocked. Current suite was last at **42 passed**.
- **⚠️ Never run mutating tests against the live DB.** A backfill test once encrypted a real
  resume with a throwaway key and lost the data. Use isolated fixtures.
- **Frontend:** there is **no JS test runner** — only `./node_modules/.bin/tsc --noEmit`
  (type-check, runnable on the host) and `eslint` / `next build`. The host has Node v22 and
  `frontend/node_modules`, so `tsc` runs on the host without Docker.
- The project convention is to verify every change (py_compile / import check / tsc / a
  targeted dry-run) and record how it was verified in the change-log entry. Several recent
  features are marked "live UI check pending manual QA" — exercising those end-to-end is
  genuine outstanding work.

## 12. Git & branching

- Canonical working branch: **`beta`**.
- Remotes: `origin` = `DineshBastin04/tyhire` (upstream; `Suriyan12` has **no push
  access** — 403), `fork` = `Suriyan12/tyhire` (pushable), plus a personal mirror. Earlier
  fixes were merged upstream via PRs.
- `gh` CLI is **not** installed on the dev host and the in-app browser is not signed in to
  GitHub, so PRs are opened via pre-filled compare URLs rather than automated.
- Keep the Windows coturn port edit in `docker-compose.yml` **uncommitted** so `beta`
  tracks upstream.

<PAGEBREAK>

## 13. Where to continue — suggested next steps

Deferred follow-ups that are noted in the code/change log and ready to pick up:

**Correctness / robustness**

- Adopt **Alembic** for real migrations and retire the swallowed ad-hoc `ALTER` statements.
- Re-audit and close the **remaining unauthenticated interview endpoints** (item 10.1).
- Fix **`voice_verification` fail-open** to degrade to review like `identity_check` does.
- Move **in-memory single-process state** (signaling, live buffers, caches, sweepers) to a
  shared store (e.g. Redis) before any multi-worker deploy.

**Features already scoped as "next phase"**

- **Live answer-performance bar v2** — add behavioural parameters and weighting so the bar
  reflects more than answer accuracy; persist live auto scores server-side so a
  mid-interview refresh keeps them (today only rated scores survive a refresh).
- **Interview scorer** — plug in per-question **difficulty weighting** (needs difficulty
  persisted per question) and the **experience_mismatch** confidence drop (needs resume
  skill-years ↔ topic mapping). Both slot into the existing `interview_scorer` math.
- **L1 video storage optimisation** — store the extracted audio instead of the full
  (possibly large) video to save disk; stream large uploads instead of reading them fully
  into memory.
- **`excessive_motion` debounce** on the candidate frontend (it over-emits; scoring already
  tolerates it after the integrity calibration fix, but the raw volume is wasteful).

**Platform**

- An **org/owner access-control boundary** (item 10.6) if multi-team isolation is needed.
- A **frontend test harness** (vitest/RTL) — none exists today.
- Flip the login cookie to **`secure=True`** and review CORS for an HTTPS production deploy.

## 14. Conventions to keep

- **Update `PROJECT_NOTES.md`'s change log on every change** — atomic, newest-first, with
  what / why / files / how-verified.
- **Backend runs in Docker only**; put the OpenAI key in the root `.env` and
  `--force-recreate` after changing it.
- **Reset the DB (`down -v`) after any model/schema change** until Alembic lands.
- **Respect `frontend/AGENTS.md`** — read `node_modules/next/dist/docs/` before
  Next.js-specific code.
- **Never run mutating tests against the live DB.**

---

*Maintained alongside `PROJECT_NOTES.md`. This handoff is a snapshot; the change log is the
authority.*
