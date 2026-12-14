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


# ── Reverse of the above: read a JD the recruiter already has and pull the structured
# fields back out, so the whole form can be pre-filled from a paste instead of typed by
# hand. Extraction, not generation — so it runs on the deterministic default (temperature 0)
# and must never invent a value the JD does not state.
EXTRACT_TOOL = {
    "type": "function",
    "function": {
        "name": "record_extracted_job_fields",
        "description": (
            "Records the structured hiring fields pulled out of a pasted job description so a "
            "recruiter's job form can be pre-filled."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "The role title as stated in the JD (e.g. 'Senior Backend Engineer'). Empty string if none is stated.",
                },
                "required_skills": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Must-have / required skills the JD mandates, most important first.",
                },
                "secondary_skills": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Nice-to-have / preferred / bonus skills the JD mentions as a plus, not a requirement.",
                },
                "min_years_experience": {
                    "type": ["number", "null"],
                    "description": "Minimum years of experience as a single number (e.g. '3-5 years' -> 3). Null if the JD states no minimum.",
                },
                "level": {
                    "type": ["string", "null"],
                    "enum": ["fresher", "experienced", None],
                    "description": "'fresher' only if the JD is explicitly entry-level / 0 years / campus; otherwise 'experienced'. Null if genuinely unclear.",
                },
                "work_mode": {
                    "type": ["string", "null"],
                    "enum": ["remote", "hybrid", "onsite", None],
                    "description": "Work mode if the JD states one; null if it does not.",
                },
                "allowed_locations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Work locations/cities the JD names. Empty if none stated or the role is fully remote.",
                },
                "max_notice_period_days": {
                    "type": ["integer", "null"],
                    "description": "Maximum notice period in DAYS if the JD states one (e.g. 'immediate joiner' -> 0, '2 months' -> 60). Null if not mentioned.",
                },
                "salary_min_lpa": {
                    "type": ["number", "null"],
                    "description": "Minimum salary in LPA (lakhs per annum) as a number if the JD states a figure or range. Null if no salary is mentioned.",
                },
                "salary_max_lpa": {
                    "type": ["number", "null"],
                    "description": "Maximum salary in LPA (lakhs per annum). Null if no salary is mentioned.",
                },
            },
            "required": ["required_skills"],
        },
    },
}

EXTRACT_PROMPT = (
    "You extract structured hiring fields from a pasted job description so a recruiter's "
    "form can be pre-filled. Fill each field ONLY from what the JD actually states or "
    "clearly implies. This is the most important rule: if the JD does not mention something "
    "— a salary, a location, a notice period, a years figure — leave that field null or an "
    "empty list. Never invent a value to be helpful; a wrong pre-filled number is worse than "
    "a blank the recruiter fills in themselves. Convert experience ranges to the minimum as "
    "one number, notice periods to whole days, and salary to LPA numbers."
)


def extract_job_fields(jd_text: str) -> dict:
    """Reads a complete JD and returns the structured fields for the create-job form.
    Deterministic (uses call_tool's temperature-0 default): the same JD should always
    pre-fill the form the same way. Raises OpenAIToolError on failure, which the endpoint
    turns into a 502 — a failed extraction just means the recruiter fills the form by hand,
    so nothing downstream depends on it succeeding."""
    return call_tool(
        system=EXTRACT_PROMPT,
        user_content=f"Job description to extract fields from:\n\n{jd_text}",
        tool=EXTRACT_TOOL,
    )
