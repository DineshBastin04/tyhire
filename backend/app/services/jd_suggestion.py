from app.services.openai_client import call_tool

SUGGEST_TOOL = {
    "type": "function",
    "function": {
        "name": "record_jd_suggestion",
        "description": "Records a suggested job description and required-skills list for a role.",
        "parameters": {
            "type": "object",
            "properties": {
                "jd_text": {
                    "type": "string",
                    "description": (
                        "A complete, realistic job description: role overview, key "
                        "responsibilities, and requirements. Plain text, no markdown headers."
                    ),
                },
                "required_skills": {
                    "type": "array",
                    "description": "5-12 concrete required/preferred skills, most important first.",
                    "items": {"type": "string"},
                },
            },
            "required": ["jd_text", "required_skills"],
        },
    },
}

FROM_DETAILS_PROMPT = (
    "You draft realistic job descriptions for an ATS. Given the role details below (title, "
    "seniority, required skills, minimum experience, work mode, eligible locations, notice "
    "period and any recruiter notes), write a complete JD — role overview, key "
    "responsibilities, and a requirements section — that is CONSISTENT WITH EVERY detail "
    "provided. Reflect the stated seniority and minimum years of experience, the work mode, "
    "and the required skills explicitly in the responsibilities and requirements; weave in the "
    "recruiter's notes. Do not contradict or omit any detail given. This is a starting draft "
    "the recruiter will edit — be concrete and realistic for the role, not generic filler. "
    "Then output a required-skills list consistent with the JD (keep the skills the recruiter "
    "listed, ordered most-important-first, adding only closely-related ones the role clearly "
    "needs)."
)

IMPROVE_DRAFT_PROMPT = (
    "You improve an HR-written draft job description for an ATS. Expand and clarify it — "
    "fix vague responsibilities, add missing standard sections if absent, keep everything "
    "the draft already specifies (seniority, must-have tools, tone) rather than replacing it, "
    "and make it CONSISTENT WITH the structured role details below (seniority, required "
    "skills, minimum experience, work mode, locations, notice period, recruiter notes). "
    "Also extract/complete a required-skills list consistent with the (improved) JD. This is "
    "still a draft the recruiter will edit further, not a final posting."
)


def _format_details(
    title: str,
    *,
    requirements_notes: str | None,
    required_skills: list[str] | None,
    level: str | None,
    work_mode: str | None,
    min_years_experience: float | None,
    allowed_locations: list[str] | None,
    max_notice_period_days: int | None,
) -> str:
    """Assembles the structured role details into a labelled block for the model. Only
    includes the fields the recruiter actually filled in, so a partial form never produces
    lines like 'Work mode: None' that the model might echo into the JD."""
    lines = [f"Job title: {title}"]
    if level:
        lines.append(f"Seniority: {level}")
    if min_years_experience is not None:
        lines.append(f"Minimum years of experience required: {min_years_experience}")
    if work_mode:
        lines.append(f"Work mode: {work_mode}")
    if required_skills:
        lines.append("Required / important skills: " + ", ".join(required_skills))
    if allowed_locations:
        lines.append("Eligible work locations: " + ", ".join(allowed_locations))
    if max_notice_period_days is not None:
        lines.append(f"Maximum notice period accepted: {max_notice_period_days} days")
    if requirements_notes and requirements_notes.strip():
        lines.append("Recruiter's notes on responsibilities / requirements:\n" + requirements_notes.strip())
    return "\n".join(lines)


def suggest_job_description(
    title: str,
    draft_jd_text: str | None,
    *,
    requirements_notes: str | None = None,
    required_skills: list[str] | None = None,
    level: str | None = None,
    work_mode: str | None = None,
    min_years_experience: float | None = None,
    allowed_locations: list[str] | None = None,
    max_notice_period_days: int | None = None,
) -> dict:
    details = _format_details(
        title,
        requirements_notes=requirements_notes,
        required_skills=required_skills,
        level=level,
        work_mode=work_mode,
        min_years_experience=min_years_experience,
        allowed_locations=allowed_locations,
        max_notice_period_days=max_notice_period_days,
    )

    if draft_jd_text and draft_jd_text.strip():
        system = IMPROVE_DRAFT_PROMPT
        user_content = f"{details}\n\nExisting draft JD:\n{draft_jd_text}"
    else:
        system = FROM_DETAILS_PROMPT
        user_content = details

    # The one caller that opts out of the deterministic default: this is a drafting aid,
    # and HR clicking "Generate" a second time on the same details expects another angle to
    # pick from, not the identical paragraph back. Nothing downstream scores or compares this
    # text, so variation here costs nothing.
    return call_tool(
        system=system, user_content=user_content, tool=SUGGEST_TOOL, temperature=0.8, seed=None
    )
