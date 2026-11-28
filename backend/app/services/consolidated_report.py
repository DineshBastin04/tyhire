import logging
import uuid
from typing import Any
from fpdf import FPDF
from sqlalchemy.orm import Session

from app.models.candidate import AuditLog, Candidate
from app.models.job import Job
from app.models.interview import IdentityCheck, IntegrityFlag, InterviewSession
from app.services import smtp_settings

logger = logging.getLogger(__name__)

_CHAR_REPLACEMENTS = {
    "✓": "[Yes]", "✔": "[Yes]",
    "✗": "[No]", "✘": "[No]",
    "—": "-", "–": "-",
    "‘": "'", "’": "'",
    "“": '"', "”": '"',
    "…": "...",
}


def _sanitize(text: str) -> str:
    for orig, rep in _CHAR_REPLACEMENTS.items():
        text = text.replace(orig, rep)
    if any(ord(ch) > 255 for ch in text):
        text = text.encode("latin-1", "replace").decode("latin-1")
    return text


def build_consolidated_report(db: Session, session_id: uuid.UUID) -> dict[str, Any]:
    session = db.get(InterviewSession, session_id)
    if not session:
        raise ValueError(f"Interview session {session_id} not found")

    candidate = db.get(Candidate, session.candidate_id) if session.candidate_id else None
    job = db.get(Job, session.job_id) if session.job_id else None
    flags = db.query(IntegrityFlag).filter(IntegrityFlag.session_id == session.id).all()
    identity_check = (
        db.query(IdentityCheck)
        .filter(IdentityCheck.session_id == session.id)
        .order_by(IdentityCheck.created_at.desc())
        .first()
    )

    # Consolidated scorecard metrics
    fit_score = candidate.fit_score if candidate else None
    effective_fit_score = fit_score
    if candidate and candidate.manual_score_adjustment:
        effective_fit_score = max(0.0, min(100.0, (fit_score or 0) + candidate.manual_score_adjustment))

    # Headline Interview Score. Preferred source is the automatic post-interview AI evaluation
    # (services/interview_scorer.py), computed from the full transcript on every interview; this is
    # what makes the scorecard dynamic instead of blank. If that didn't run or found too little
    # transcript, we fall back to the average of any questions the interviewer evaluated LIVE.
    # Live per-question evals are always kept as detail regardless of which drives the headline.
    auto_eval = session.interview_ai_evaluation if isinstance(session.interview_ai_evaluation, dict) else None

    qa_evals_list = session.qa_evaluations or []
    scored_accuracies = [
        e["accuracy_score"]
        for e in qa_evals_list
        if isinstance(e, dict) and isinstance(e.get("accuracy_score"), (int, float))
    ]
    live_avg = round(sum(scored_accuracies) / len(scored_accuracies), 1) if scored_accuracies else None

    auto_overall = auto_eval.get("overall_score") if auto_eval else None
    if isinstance(auto_overall, (int, float)):
        interview_qa_score = round(float(auto_overall), 1)
        interview_score_source = "auto"
        evaluated_questions_count = auto_eval.get("evaluated_questions_count") or len(auto_eval.get("per_question") or [])
    elif live_avg is not None:
        interview_qa_score = live_avg
        interview_score_source = "live"
        evaluated_questions_count = len(scored_accuracies)
    else:
        interview_qa_score = None
        interview_score_source = "none"
        evaluated_questions_count = 0

    # Algorithm v1 fields (services/interview_scorer.py): K/A shown separately, plus confidence,
    # mismatch flags, and the advisory lean. All None/empty when the auto pass didn't run.
    interview_breakdown = (auto_eval or {}).get("breakdown") or None  # {knowledge, articulation}
    interview_summary = (auto_eval or {}).get("summary") or None
    interview_recommendation = (auto_eval or {}).get("recommendation") or None  # == lean
    interview_lean = (auto_eval or {}).get("lean") or None
    interview_knowledge = (auto_eval or {}).get("knowledge") if auto_eval else None
    interview_articulation = (auto_eval or {}).get("articulation") if auto_eval else None
    interview_confidence = (auto_eval or {}).get("confidence") or None
    interview_confidence_reasons = (auto_eval or {}).get("confidence_reasons") or []
    interview_flags = (auto_eval or {}).get("flags") or []
    interview_auto_questions = (auto_eval or {}).get("per_question") or []

    return {
        "session_id": str(session.id),
        "candidate_name": session.candidate_name,
        "candidate_email": candidate.email if candidate else None,
        # Prefer a linked Job's title; else the title typed at scheduling (TYH-020); else N/A.
        "job_title": (job.title if job else None) or session.job_title or "N/A",
        "interview_date": session.started_at.strftime("%Y-%m-%d %H:%M UTC") if session.started_at else "N/A",
        "status": session.status.value,
        "fit_score": effective_fit_score,
        "fit_score_breakdown": candidate.score_breakdown if candidate else None,
        "interview_qa_score": interview_qa_score,
        "interview_score_source": interview_score_source,
        # Lets the scorecard show a "scoring in progress" state: post-interview transcription +
        # AI scoring runs in the background after the call ends, so for ~30-60s the auto score is
        # not ready yet ("pending"). "done" = finished, "failed" = gave up, None = no recording.
        "transcript_status": session.transcript_status,
        "interview_score_breakdown": interview_breakdown,
        "interview_knowledge": interview_knowledge,
        "interview_articulation": interview_articulation,
        "interview_summary": interview_summary,
        "interview_recommendation": interview_recommendation,
        "interview_lean": interview_lean,
        "interview_confidence": interview_confidence,
        "interview_confidence_reasons": interview_confidence_reasons,
        "interview_flags": interview_flags,
        "interview_auto_questions": interview_auto_questions,
        "evaluated_questions_count": evaluated_questions_count,
        "integrity_score": session.integrity_score,
        "integrity_needs_review": session.integrity_needs_review,
        "flagged_moments_count": len(flags),
        "flagged_moments": [
            {
                "session_offset_ms": f.session_offset_ms,
                "severity": f.severity,
                "summary": f.summary,
                "reviewed": f.reviewed,
                "reviewer_decision": f.reviewer_decision,
            }
            for f in flags
        ],
        "identity_verification": {
            "verdict": identity_check.match_verdict if identity_check else "not_performed",
            "confidence": identity_check.match_confidence if identity_check else None,
            "cleared_by_hr": identity_check.cleared_by_hr if identity_check else False,
        },
        "sentiment_trend": session.sentiment_trend,
        "voice_tone_analysis": session.voice_tone_analysis,
        "facial_affect_analysis": session.facial_affect_analysis,
        "qa_analysis": session.qa_analysis,
        "qa_evaluations": session.qa_evaluations or [],
        "interviewer_decision": session.interviewer_live_decision,
        "interviewer_notes": session.interviewer_live_notes,
        "transcript_preview": (session.merged_transcript or session.transcript or "")[:2000],
    }


def build_consolidated_report_pdf(report: dict[str, Any]) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Title
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "Consolidated Interview Evaluation Scorecard", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Candidate & Job Info
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(35, 6, "Candidate:", 0, 0)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 6, _sanitize(report.get("candidate_name") or "Unnamed"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(35, 6, "Role / Job:", 0, 0)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 6, _sanitize(report.get("job_title") or "N/A"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(35, 6, "Date & Time:", 0, 0)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 6, _sanitize(str(report.get("interview_date"))), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # ---- Decision Summary --------------------------------------------------------------------
    # One consolidated, at-a-glance block HR reads FIRST: every signal pulled together plus the
    # specific things to look at before deciding. Deliberately NOT an automated hire/reject —
    # the platform's stated philosophy is that AI signals are human-review aids. See below banner
    # for the detailed numbers and the later sections for the full evidence.
    _iv = report.get("interview_qa_score")
    _src_lbl = {"auto": "AI, full interview", "live": "live per-question"}.get(
        report.get("interview_score_source"), ""
    )
    _iv_txt = (f"{_iv:.0f}/100" + (f" [{_src_lbl}]" if _src_lbl else "")) if _iv is not None else "Not scored"
    _fit = report.get("fit_score")
    _fit_txt = f"{_fit:.0f}/100" if _fit is not None else "Not scored"
    # Shown as cheating RISK (0 = clean, 100 = many/serious red flags) — the inverse of the stored
    # integrity_score (100 = clean) — so it reads the intuitive way under a "Cheating Risk" label.
    _integ = report.get("integrity_score")
    if _integ is None:
        _risk_txt = "Pending"
    else:
        _risk = max(0.0, min(100.0, 100.0 - _integ))
        _band = "Low risk" if _risk <= 15 else ("Some risk" if _risk <= 40 else "High risk")
        _risk_txt = f"{_risk:.0f}/100 ({_band})"

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "Decision Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 5, _sanitize(
        f"Interview: {_iv_txt}    AI Fit: {_fit_txt}    Cheating Risk: {_risk_txt}"),
        new_x="LMARGIN", new_y="NEXT")

    _lean = report.get("interview_lean") or report.get("interview_recommendation")
    _conf = report.get("interview_confidence")
    _synthesis = []
    if _lean:
        _synthesis.append(f"Advisory lean: {_lean}")
    if _conf:
        _synthesis.append(f"Assessment confidence: {str(_conf).capitalize()}")
    if _synthesis:
        pdf.multi_cell(0, 5, _sanitize("   |   ".join(_synthesis)), new_x="LMARGIN", new_y="NEXT")

    _dec = report.get("interviewer_decision")
    if _dec:
        pdf.multi_cell(0, 5, _sanitize(f"Interviewer decision: {str(_dec).capitalize()}"),
                       new_x="LMARGIN", new_y="NEXT")

    # Key points for review — the concrete things that should change or confirm an HR decision.
    _points: list[str] = []
    if report.get("transcript_status") == "pending":
        _points.append("Interview score is still being computed - re-open the report shortly.")
    elif _iv is None:
        _points.append("No reliable interview score (transcript too thin) - weigh the interviewer's "
                       "read and resume fit more heavily.")
    for _f in (report.get("interview_flags") or []):
        _ft = str(_f.get("type", "")).replace("_", " ").capitalize()
        _fe = str(_f.get("evidence", "")).strip()
        _points.append(f"AI flag - {_ft}: {_fe}" if _fe else f"AI flag - {_ft}")
    if report.get("integrity_needs_review"):
        _points.append("Cheating risk needs human review (flagged moments listed below).")
    _idv = report.get("identity_verification") or {}
    _verdict = _idv.get("verdict")
    if _verdict and _verdict not in ("match", "verified", "pass") and not _idv.get("cleared_by_hr"):
        _points.append(f"Identity not confirmed (verdict: {_verdict}) - confirm before selecting.")

    if _points:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 5, "Key points for review:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for _p in _points[:10]:
            pdf.multi_cell(0, 5, _sanitize(f"- {_p}"), new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5, "No blocking flags - clean, well-evidenced session.", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4, _sanitize(
        "Advisory only - these are review aids, not an automated hiring decision. HR makes the "
        "final selection using the detail below."), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Executive Score Banner
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "Overall Consolidated Ratings", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    iv = report.get("interview_qa_score")
    n_eval = report.get("evaluated_questions_count") or 0
    source = report.get("interview_score_source")
    source_label = {"auto": "AI, full interview", "live": "live per-question"}.get(source, "")
    if iv is not None:
        iv_str = f"{iv:.0f}/100 ({n_eval} Q{', ' + source_label if source_label else ''})"
    else:
        iv_str = "Not scored (transcript too thin)"
    fit = report.get("fit_score")
    fit_str = f"{fit:.0f}/100" if fit is not None else "Not Scored"
    integ = report.get("integrity_score")
    # Cheating risk = 100 - integrity_score (0 = clean, 100 = many/serious red flags).
    risk_str = f"{max(0.0, min(100.0, 100.0 - integ)):.0f}/100" if integ is not None else "Pending"
    decision = report.get("interviewer_decision") or "No decision"

    pdf.cell(0, 7, f"Interview Score: {iv_str}", 1, 1, "C")
    pdf.cell(60, 7, f"AI Fit (Resume): {fit_str}", 1, 0, "C")
    pdf.cell(65, 7, f"Cheating Risk: {risk_str}", 1, 0, "C")
    pdf.cell(65, 7, f"Interviewer Decision: {decision.capitalize()}", 1, 1, "C")
    pdf.ln(4)

    # Automatic AI interview evaluation (advisory, algorithm v1) — Knowledge & Articulation shown
    # separately, assessment confidence, mismatch flags, and the advisory lean. The score math is
    # done in code; the model only supplied per-question evidence.
    k = report.get("interview_knowledge")
    a = report.get("interview_articulation")
    lean = report.get("interview_lean") or report.get("interview_recommendation")
    confidence = report.get("interview_confidence")
    conf_reasons = report.get("interview_confidence_reasons") or []
    ai_flags = report.get("interview_flags") or []
    summary = report.get("interview_summary")
    if source == "auto":
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 6, "AI Interview Evaluation (advisory)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)

        def _n(v: Any) -> str:
            return f"{v:.0f}" if isinstance(v, (int, float)) else "-"

        pdf.cell(0, 5,
            f"Knowledge (K): {_n(k)}/100   |   Articulation (A): {_n(a)}/100",
            new_x="LMARGIN", new_y="NEXT")
        if lean:
            pdf.cell(0, 5, f"Advisory lean: {_sanitize(str(lean))}", new_x="LMARGIN", new_y="NEXT")
        if confidence:
            reasons = "; ".join(str(r) for r in conf_reasons)
            pdf.multi_cell(0, 5, _sanitize(f"Assessment confidence: {confidence.capitalize()}"
                                           + (f" ({reasons})" if reasons else "")),
                           new_x="LMARGIN", new_y="NEXT")
        if ai_flags:
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 5, "Flags (override the score-based lean):", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            for f in ai_flags:
                ftype = _sanitize(str(f.get("type", "")).replace("_", " ").capitalize())
                fev = _sanitize(str(f.get("evidence", "")))
                pdf.multi_cell(0, 5, f"- {ftype}: {fev}", new_x="LMARGIN", new_y="NEXT")
        if summary:
            pdf.multi_cell(0, 5, _sanitize(summary), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # Interviewer Notes
    if report.get("interviewer_notes"):
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 6, "Interviewer Notes:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 5, _sanitize(report["interviewer_notes"]), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    # Proctoring & Integrity Flags
    flags = report.get("flagged_moments") or []
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, f"Cheating-Risk Analysis ({len(flags)} flagged moments)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    if not flags:
        pdf.cell(0, 6, "- Clean session: no red flags detected.", new_x="LMARGIN", new_y="NEXT")
    else:
        for f in flags[:8]:
            sec = int(f.get("session_offset_ms", 0) / 1000)
            mins = sec // 60
            secs = sec % 60
            pdf.multi_cell(
                0, 5,
                f"- [{mins:02d}:{secs:02d}] { _sanitize(f.get('summary', '')) } (Severity: {f.get('severity', 0)})",
                new_x="LMARGIN", new_y="NEXT",
            )
    pdf.ln(3)

    # Sentiment & Voice/Facial Affect
    sentiment = report.get("sentiment_trend")
    voice = report.get("voice_tone_analysis")
    facial = report.get("facial_affect_analysis")

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "Sentiment, Voice & Facial Engagement", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)

    if sentiment and isinstance(sentiment, dict):
        summary = _sanitize(sentiment.get("summary", "N/A"))
        pdf.multi_cell(0, 5, f"Sentiment Trend: {summary}", new_x="LMARGIN", new_y="NEXT")

    if voice and isinstance(voice, dict) and not voice.get("error"):
        tone = _sanitize(str(voice.get("overall_tone", "N/A")))
        conf = _sanitize(str(voice.get("confidence_level", "N/A")))
        pdf.cell(0, 5, f"Voice Tone: {tone.capitalize()} (Confidence: {conf})", new_x="LMARGIN", new_y="NEXT")

    if facial and isinstance(facial, dict) and not facial.get("error") and facial.get("face_visible"):
        affect = _sanitize(str(facial.get("overall_affect", "N/A")))
        tension = _sanitize(str(facial.get("tension_level", "N/A")))
        pdf.cell(0, 5, f"Facial Affect: {affect.capitalize()} (Tension Level: {tension})", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Q&A Exchanges & Evaluated Question Accuracy Breakdown
    qa_evals = report.get("qa_evaluations") or []
    if qa_evals:
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 7, f"Per-Question Scorecard ({len(qa_evals)} questions)", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for ev in qa_evals[:6]:
            q_txt = _sanitize(ev.get("question_text", "Question"))
            score = ev.get("accuracy_score")
            # AI accuracy and the interviewer's rating are two independent signals — label each so
            # they don't read as a contradiction (the AI judges the answer; the interviewer decides
            # whether to probe further).
            score_str = f"AI accuracy: {score:.0f}/100" if score is not None else "AI accuracy: n/a"
            rating = _sanitize(str(ev.get("rating", "")).replace("_", " ").capitalize())
            notes = _sanitize(ev.get("notes", "") or "")

            pdf.set_font("Helvetica", "B", 9)
            pdf.multi_cell(0, 5, f"Q: {q_txt} [{score_str} | Interviewer: {rating}]", new_x="LMARGIN", new_y="NEXT")
            if notes:
                pdf.set_font("Helvetica", "I", 8)
                pdf.multi_cell(0, 4, f"  Notes: {notes}", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        pdf.ln(2)

    qa = report.get("qa_analysis")
    if qa and isinstance(qa, dict) and qa.get("exchanges"):
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 7, "Q&A Assessment Summary", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        for ex in qa["exchanges"][:4]:
            q = _sanitize(ex.get("question", ""))
            a = _sanitize(ex.get("answer", ""))
            v = _sanitize(ex.get("verdict", "").replace("_", " ").capitalize())
            pdf.set_font("Helvetica", "B", 9)
            pdf.multi_cell(0, 5, f"Q: {q}", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.multi_cell(0, 5, f"A: {a} [{v}]", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

    return bytes(pdf.output())


def send_consolidated_report(db: Session, session_id: uuid.UUID, recipient_email: str) -> dict[str, Any]:
    report = build_consolidated_report(db, session_id)
    pdf_bytes = build_consolidated_report_pdf(report)

    candidate_name = report.get("candidate_name") or "the candidate"
    _integ = report.get("integrity_score")
    _risk_txt = f"{max(0.0, min(100.0, 100.0 - _integ)):.0f}/100" if _integ is not None else "Pending"
    body = (
        f"Consolidated interview evaluation for {candidate_name}.\n\n"
        f"Overall fit score: {report.get('fit_score')}\n"
        f"Cheating risk: {_risk_txt}  (0 = clean, 100 = many/serious red flags)\n\n"
        f"The full evaluation scorecard is attached as a PDF.\n\n"
        f"— TyHire"
    )

    # Actually email the report (TYH-003). Raises SmtpNotConfiguredError / SmtpSendError, which
    # the API layer turns into a clear 409/502 — the audit row is written only after a real send
    # succeeds, so "report sent" in the log/audit trail never overstates what happened.
    smtp_settings.send_email(
        to_email=recipient_email,
        subject=f"Interview Evaluation — {candidate_name}",
        body_text=body,
        attachments=[(f"evaluation_{session_id}.pdf", pdf_bytes, "application", "pdf")],
    )

    db.add(
        AuditLog(
            interview_session_id=session_id,
            actor="system",
            action="consolidated_report_sent",
            detail={
                "recipient": recipient_email,
                "candidate_name": report.get("candidate_name"),
                "fit_score": report.get("fit_score"),
                "integrity_score": report.get("integrity_score"),
                "pdf_size_bytes": len(pdf_bytes),
            },
        )
    )
    db.commit()

    logger.info("Consolidated report emailed to %s for session %s", recipient_email, session_id)

    return {
        "status": "sent",
        "recipient": recipient_email,
        "session_id": str(session_id),
        "report": report,
    }
