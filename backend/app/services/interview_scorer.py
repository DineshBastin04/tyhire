"""Post-interview automatic scoring — algorithm v1.

Runs once when an interview finishes (``_process_recordings_and_save`` in ``api/v1/interviews.py``)
and turns the interview transcript into a *reproducible, auditable* score.

Why it's shaped this way (see the design discussion / PROJECT_NOTES):

* **The model never produces the overall score.** It only extracts per-question *evidence* —
  knowledge, articulation, an evidence tier, and whether the words look garbled by transcription
  (ASR). ALL the arithmetic (aggregation, mismatch flags, confidence, routing) happens here in code,
  so the same transcript always yields the same number and every step can be explained.
* **Knowledge (K) and articulation (A) are scored in two SEPARATE passes.** A single LLM pass
  blends "is it correct" with "is it well said", which defeats the false-positive / false-negative
  detection that depends on K and A disagreeing. Pass 1 scores knowledge with an articulation-blind
  rubric and fixes the question list; pass 2 scores articulation for exactly those questions,
  ignoring correctness. Two calls, far less leakage.
* **It surfaces false positives and false negatives instead of hiding them.** "Knows it, explains
  it badly" (false negative) and "fluent but hollow" (false positive) each raise a flag; the
  follow-up collapse check (knowledge drops when the same topic is probed deeper) is the strongest
  hollow-knowledge signal. Any flag forces a "needs human review" lean regardless of the number.
* **Honest about missing data.** Transcription loses words; too few answers or too little candidate
  speech, or the model judging there isn't enough signal, returns "Not scored" rather than a
  fabricated number.
* **Advisory only.** Output is a lean + flags for a human reviewer. Nothing auto-rejects.

Every threshold lives in ``config.py`` (``interview_score_*``) and is a starting value to be tuned
on real interviews, not a validated constant.
"""

import logging
import statistics
from typing import Any

from app.core.config import settings
from app.services.openai_client import OpenAIToolError, call_tool

logger = logging.getLogger(__name__)

# Below this many characters there is effectively no interview to read; skip the AI calls entirely.
_MIN_TRANSCRIPT_CHARS = 120

_NEEDS_REVIEW_LEAN = "Needs human review / follow-up probe"

# --- Pass 1: knowledge only -------------------------------------------------------------------
KNOWLEDGE_TOOL = {
    "type": "function",
    "function": {
        "name": "extract_answer_knowledge",
        "description": (
            "Extract the genuine TECHNICAL / role-relevant question-answer exchanges from an "
            "interview transcript and score ONLY the candidate's knowledge — the correctness and "
            "substance of the claims. Do NOT reward or penalise phrasing, fluency, grammar or "
            "confidence here. IGNORE and do NOT list non-technical exchanges: greetings and small "
            "talk, personal/rapport questions (how are you, where are you from, how was your "
            "weekend), scheduling/logistics chatter, connection or setup checks (can you hear me, is "
            "this working, your screen is frozen), and transcription noise or filler. The interviewer "
            "need not ask every suggested question — 2-3 real technical questions is a complete "
            "interview. Never invent questions or answers that are not in the transcript."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "enough_signal": {
                    "type": "boolean",
                    "description": (
                        "True only if there is enough substantive TECHNICAL candidate speech to "
                        "fairly judge the interview. False for an empty/near-empty transcript, one "
                        "that is only greetings/small talk/logistics, or one with no real technical "
                        "answers. Base this on genuine technical content, not raw transcript length."
                    ),
                },
                "summary": {
                    "type": "string",
                    "description": "2-3 sentence factual summary of how the candidate did, for a human reviewer.",
                },
                "questions": {
                    "type": "array",
                    "description": "One entry per distinct TECHNICAL/role-relevant answered exchange actually found in the transcript. Do NOT include greetings, personal/rapport questions, logistics/scheduling, setup/connection checks, or noise.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "q_id": {"type": "integer", "description": "Sequential id starting at 0, in transcript order."},
                            "topic": {"type": "string", "description": "Short topic label, e.g. 'kafka_consumer_groups'. Same wording for an initial question and its follow-up so they can be paired."},
                            "question": {"type": "string", "description": "The question as asked, or the best-inferred topic if only the answer is present."},
                            "is_followup": {"type": "boolean", "description": "True if this question drills deeper into a topic already asked about earlier."},
                            "knowledge": {"type": "number", "description": "0-100: correctness/substance of the CLAIMS only. Ignore phrasing."},
                            "evidence": {
                                "type": "string",
                                "enum": ["none", "generic", "specific"],
                                "description": "none = no real content; generic = textbook definition, no mechanism/example; specific = concrete mechanism, trade-off, number, or real production example.",
                            },
                            "asr_suspect": {"type": "boolean", "description": "True if technical terms in this answer look garbled/mis-transcribed, so the text may understate what was said."},
                        },
                        "required": ["q_id", "topic", "question", "is_followup", "knowledge", "evidence", "asr_suspect"],
                    },
                },
            },
            "required": ["enough_signal", "summary", "questions"],
        },
    },
}

KNOWLEDGE_SYSTEM = (
    "You are a strict technical interviewer extracting evidence from an interview transcript for a "
    "scoring system that does its own math. Score ONLY knowledge: the correctness and depth of the "
    "candidate's claims. Completely ignore eloquence, grammar, structure and confidence — those are "
    "scored elsewhere. Judge strictly on what the candidate ACTUALLY said; do not reward "
    "confident-sounding filler and do not invent questions that were never asked. Mark asr_suspect "
    "when technical terms look garbled by speech-to-text, because transcription loses words and the "
    "candidate should not be penalised for that. Pair an initial question and its deeper follow-up "
    "by giving them the same topic label. If there is too little to judge, set enough_signal=false. "
    "Interviews also contain greetings, small talk, personal/rapport questions, scheduling and "
    "connection-check chatter, and transcription noise — EXCLUDE all of that entirely: do not list it "
    "as a question and do not let it affect the score. The interviewer may ask only a few questions "
    "(2-3 real technical questions is a complete interview), so judge the technical answers that ARE "
    "present rather than expecting a fixed number."
)

# --- Pass 2: articulation only ----------------------------------------------------------------
ARTICULATION_TOOL = {
    "type": "function",
    "function": {
        "name": "score_answer_articulation",
        "description": (
            "For each listed question, score ONLY how well the candidate articulated the answer — "
            "structure, clarity, organisation. Completely ignore whether the answer is correct."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "questions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "q_id": {"type": "integer", "description": "The q_id of the question being scored."},
                            "articulation": {"type": "number", "description": "0-100: clarity and structure only. A correct-but-rambling answer scores low; a clear-but-wrong answer scores high."},
                        },
                        "required": ["q_id", "articulation"],
                    },
                },
            },
            "required": ["questions"],
        },
    },
}

ARTICULATION_SYSTEM = (
    "You score ONLY articulation — how clearly and coherently each answer is expressed: structure, "
    "logical flow, clarity. IGNORE correctness entirely: a clear explanation of a wrong idea is "
    "well-articulated (high), a correct idea delivered as a rambling word-salad is poorly "
    "articulated (low). Score every q_id in the provided list."
)


def _clip(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return round(max(0.0, min(100.0, float(value))), 1)


def _candidate_word_count(transcript: str) -> int:
    """Words the candidate spoke. The merged transcript labels lines ``[Candidate] ...`` /
    ``[Interviewer] ...``; count only the candidate's. A candidate-only transcript (no labels at
    all) falls back to counting everything, since then every word is theirs."""
    lines = transcript.splitlines()
    labeled = [ln for ln in lines if ln.startswith("[Candidate]") or ln.startswith("[Interviewer]")]
    if labeled:
        text = " ".join(ln[len("[Candidate]"):] for ln in lines if ln.startswith("[Candidate]"))
    else:
        text = transcript
    return len(text.split())


def _not_scored(reason: str) -> dict[str, Any]:
    return {
        "overall_score": None,
        "knowledge": None,
        "articulation": None,
        "breakdown": {"knowledge": None, "articulation": None},
        "confidence": None,
        "confidence_reasons": [],
        "flags": [],
        "lean": None,
        "recommendation": "insufficient_data",
        "summary": reason,
        "per_question": [],
        "evaluated_questions_count": 0,
        "scored_count": 0,
        "source": "auto",
        "algorithm_version": "v1",
    }


def _run_knowledge_pass(transcript: str, job_context: str) -> dict[str, Any]:
    return call_tool(
        system=KNOWLEDGE_SYSTEM,
        user_content=f"Role context: {job_context}\n\nInterview transcript:\n\n{transcript}",
        tool=KNOWLEDGE_TOOL,
    )


def _run_articulation_pass(transcript: str, questions: list[dict]) -> dict[int, float]:
    """Second pass: given the fixed question list from pass 1, score articulation for each. Keyed
    back by q_id so it aligns 1:1 with the knowledge pass. Best-effort — a failure here just means
    articulation defaults to the knowledge value per question (neutral, no penalty)."""
    listing = "\n".join(f"- q_id {q['q_id']}: {q.get('question') or q.get('topic')}" for q in questions)
    try:
        result = call_tool(
            system=ARTICULATION_SYSTEM,
            user_content=(
                f"Interview transcript:\n\n{transcript}\n\n"
                f"Score articulation (clarity/structure only) for each of these questions:\n{listing}"
            ),
            tool=ARTICULATION_TOOL,
        )
    except OpenAIToolError as exc:
        logger.warning("Articulation pass failed: %s. Defaulting A=K per question.", exc)
        return {}
    out: dict[int, float] = {}
    for item in result.get("questions") or []:
        if not isinstance(item, dict):
            continue
        a = _clip(item.get("articulation"))
        qid = item.get("q_id")
        if a is not None and isinstance(qid, int):
            out[qid] = a
    return out


def score_interview(transcript: str | None, job_context: str = "this role") -> dict[str, Any]:
    """Score a finished interview with algorithm v1. Always returns the result dict; on too little
    transcript, the gate failing, or any AI failure it returns an honest "Not scored" result rather
    than raising — this runs in a best-effort background task and must never break completion."""
    text = (transcript or "").strip()
    if len(text) < _MIN_TRANSCRIPT_CHARS:
        return _not_scored("Not enough interview transcript was captured to produce a score.")

    candidate_words = _candidate_word_count(text)

    # Pass 1 — knowledge + segmentation + evidence + ASR suspicion.
    try:
        k_result = _run_knowledge_pass(text, job_context)
    except OpenAIToolError as exc:
        logger.warning("Interview scoring (knowledge pass) failed: %s.", exc)
        return _not_scored("Automatic scoring was unavailable for this interview.")

    raw_questions = [q for q in (k_result.get("questions") or []) if isinstance(q, dict)]
    summary = (k_result.get("summary") or "").strip()

    # --- Step 2: gate -------------------------------------------------------------------------
    # Hard floor: ONLY refuse to score when there is genuinely nothing to judge — the model itself
    # says there isn't enough signal, there are no answers at all, or candidate speech is below a
    # bare floor. A *thin but real* interview (e.g. the candidate's laptop died after 1-2 answers)
    # is still scored by the AI below; it's just marked `thin_interview` so the number is clearly
    # low-confidence. This implements "empty -> can't score; any real answer -> let the AI score it."
    if (
        not k_result.get("enough_signal")
        or len(raw_questions) < settings.interview_score_floor_questions
        or candidate_words < settings.interview_score_floor_candidate_words
    ):
        return _not_scored(
            summary
            or "The interview did not contain enough answered questions or candidate speech to score."
        )
    # Below the full-confidence thresholds but above the floor: score, but flag as thin.
    thin_interview = (
        len(raw_questions) < settings.interview_score_min_questions
        or candidate_words < settings.interview_score_min_candidate_words
    )

    # Pass 2 — articulation for exactly the pass-1 questions.
    articulation_by_id = _run_articulation_pass(text, raw_questions)

    # Normalise per-question records. Base weight is 1 for every question (a persisted
    # per-question difficulty bank doesn't exist yet — see PROJECT_NOTES; the ASR multiplier still
    # applies, and difficulty weighting can be plugged in here later without touching the math).
    per_q: list[dict[str, Any]] = []
    for q in raw_questions:
        qid = q.get("q_id")
        k = _clip(q.get("knowledge"))
        if k is None or not isinstance(qid, int):
            continue
        a = articulation_by_id.get(qid)
        if a is None:
            a = k  # articulation unavailable -> neutral (no gap, no penalty)
        asr = bool(q.get("asr_suspect"))
        weight = 1.0 * (settings.interview_score_asr_suspect_weight if asr else 1.0)
        per_q.append({
            "q_id": qid,
            "topic": str(q.get("topic") or "").strip(),
            "question": str(q.get("question") or "").strip(),
            "is_followup": bool(q.get("is_followup")),
            "knowledge": k,
            "articulation": a,
            "evidence": str(q.get("evidence") or "none").strip().lower(),
            "asr_suspect": asr,
            "weight": round(weight, 3),
        })

    if len(per_q) < settings.interview_score_floor_questions:
        return _not_scored(
            summary or "Too few scorable answers were found in the transcript to produce a score."
        )

    # --- Step 3: aggregate --------------------------------------------------------------------
    total_w = sum(q["weight"] for q in per_q) or 1.0
    K = sum(q["weight"] * q["knowledge"] for q in per_q) / total_w
    A = sum(q["weight"] * q["articulation"] for q in per_q) / total_w
    # Articulation can only pull the score DOWN, and only within a capped band, so a correct
    # candidate who explains things poorly can't be sunk by it.
    A_adj = A if A >= K else max(A, K - settings.interview_score_articulation_cap)
    wA = settings.interview_score_wa
    overall = (1 - wA) * K + wA * A_adj

    # --- Step 4: mismatch flags ---------------------------------------------------------------
    flags: list[dict[str, str]] = []

    # Thin interview: scored, but below the full-confidence thresholds, so the number rests on
    # little data. Flagged (not hidden) and — because any flag forces the needs-review lean below —
    # routed to a human with low confidence rather than presented as a confident verdict.
    if thin_interview:
        flags.append({
            "type": "thin_interview",
            "evidence": (
                f"Only {len(per_q)} scorable answer(s) and {candidate_words} candidate words — "
                "below the full-confidence threshold, so this score rests on limited data."
            ),
        })

    # Knows it, explains it badly -> false negative.
    fn_count = sum(
        1 for q in per_q
        if q["knowledge"] >= settings.interview_score_fn_knowledge_min
        and q["articulation"] <= settings.interview_score_fn_articulation_max
    )
    if (K - A) >= settings.interview_score_fn_gap and fn_count >= settings.interview_score_fn_min_count:
        flags.append({
            "type": "possible_false_negative",
            "evidence": f"{fn_count} answers with strong knowledge but weak articulation (K {K:.0f} vs A {A:.0f}).",
        })

    # Fluent but hollow -> false positive.
    generic_share = (
        sum(1 for q in per_q if q["evidence"] in ("none", "generic")) / len(per_q)
    )
    if (A - K) >= settings.interview_score_fp_gap and generic_share >= settings.interview_score_fp_generic_share:
        flags.append({
            "type": "possible_false_positive",
            "evidence": f"Articulate (A {A:.0f}) but {generic_share*100:.0f}% of answers were generic/empty (K {K:.0f}).",
        })

    # Follow-up collapse: knowledge drops sharply when the same topic is probed deeper. Strongest
    # hollow-knowledge signal.
    by_topic: dict[str, dict[str, float]] = {}
    for q in per_q:
        topic = q["topic"].lower()
        if not topic:
            continue
        slot = by_topic.setdefault(topic, {})
        if q["is_followup"]:
            # keep the lowest follow-up knowledge for the topic
            slot["followup"] = min(slot.get("followup", q["knowledge"]), q["knowledge"])
        else:
            slot["initial"] = max(slot.get("initial", q["knowledge"]), q["knowledge"])
    for topic, slot in by_topic.items():
        if "initial" in slot and "followup" in slot:
            drop = slot["initial"] - slot["followup"]
            if drop >= settings.interview_score_followup_collapse_drop:
                flags.append({
                    "type": "possible_false_positive",
                    "evidence": f"Knowledge collapsed on follow-up for '{topic}' ({slot['initial']:.0f} -> {slot['followup']:.0f}).",
                })

    # --- Step 5: assessment confidence (points) ----------------------------------------------
    scored_n = len(per_q)
    followups_answered = sum(1 for q in per_q if q["is_followup"])
    knowledge_values = [q["knowledge"] for q in per_q]
    knowledge_stdev = statistics.pstdev(knowledge_values) if len(knowledge_values) > 1 else 0.0
    asr_share = sum(1 for q in per_q if q["asr_suspect"]) / scored_n

    conf_points = 0
    reasons: list[str] = []
    # 2-3 technical questions is a complete interview, so 2+ earns a confidence point (5+ earns more).
    if scored_n >= 5:
        conf_points += 2
        reasons.append(f"{scored_n} questions scored")
    elif scored_n >= 2:
        conf_points += 1
        reasons.append(f"{scored_n} questions scored")
    if followups_answered >= 2:
        conf_points += 1
        reasons.append(f"{followups_answered} follow-ups answered")
    if knowledge_stdev < 20:
        conf_points += 1
        reasons.append(f"consistent knowledge (stdev {knowledge_stdev:.0f})")
    if asr_share < 0.10:
        conf_points += 1
        reasons.append("clean transcription")
    else:
        reasons.append(f"{asr_share*100:.0f}% answers transcription-suspect")
    if not flags:
        conf_points += 1
        reasons.append("no mismatch flags")
    else:
        reasons.append(f"{len(flags)} flag(s) raised")

    if conf_points >= 5:
        confidence = "high"
    elif conf_points >= 3:
        confidence = "medium"
    else:
        confidence = "low"

    # --- Step 6: routing (advisory lean) -----------------------------------------------------
    if flags or confidence == "low":
        lean = _NEEDS_REVIEW_LEAN
    elif overall >= settings.interview_score_advance_at:
        lean = "Advance"
    elif overall >= settings.interview_score_borderline_at:
        lean = "Borderline"
    else:
        lean = "Below bar"

    return {
        "overall_score": round(overall, 1),
        "knowledge": round(K, 1),
        "articulation": round(A, 1),
        "breakdown": {"knowledge": round(K, 1), "articulation": round(A, 1)},
        "confidence": confidence,
        "confidence_reasons": reasons,
        "flags": flags,
        "lean": lean,
        "recommendation": lean,  # consumed by the existing report/scorecard "lean" field
        "summary": summary or "Interview scored.",
        "per_question": per_q,
        "evaluated_questions_count": scored_n,
        "scored_count": scored_n,
        "source": "auto",
        "algorithm_version": "v1",
    }
