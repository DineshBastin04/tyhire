import uuid
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.job import JobLevel, WorkMode


class JobCreate(BaseModel):
    title: str
    jd_text: str
    required_skills: list[str] = []
    level: JobLevel = JobLevel.experienced
    work_mode: WorkMode = WorkMode.onsite

    min_years_experience: Optional[float] = Field(default=None, ge=0)
    allowed_locations: list[str] = []
    max_notice_period_days: Optional[int] = Field(default=None, ge=0)
    salary_band_min: Optional[int] = Field(default=None, ge=0)
    salary_band_max: Optional[int] = Field(default=None, ge=0)

    approve_threshold: int = 75
    decline_threshold: int = 40

    weight_skills: float = 0.20
    weight_experience: float = 0.20
    weight_education: float = 0.20
    weight_certifications: float = 0.20
    weight_communication: float = 0.20

    core_skills: list[str] = []
    secondary_skills: list[str] = []
    irrelevant_skills: list[str] = []

    is_campus_drive: bool = False
    campus_min_cgpa: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    campus_allowed_batches: list[int] = []
    campus_allowed_branches: list[str] = []
    campus_max_backlogs: Optional[int] = Field(default=None, ge=0)

    require_desktop_probe: bool = False

    @field_validator("title", "jd_text")
    @classmethod
    def _reject_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("must not be empty or whitespace-only")
        return stripped

    # Same rule as _reject_blank above, for required_skills — the one skill list the form
    # marks mandatory. A browser's `required` attribute is satisfied by a single space, and
    # the form splits on commas and drops the empties — so " " passed validation on the way
    # out and arrived here as [], and a job was created whose "mandatory" skills were
    # silently nothing. Everything downstream then scored candidates against an empty
    # required-skills list.
    #
    # core_skills and secondary_skills used to be mandatory here too, but the form was
    # simplified to a single must-have list (required_skills) plus an optional good-to-have
    # list (secondary_skills); core_skills is no longer collected. Both are now optional and
    # only get the blank-tidy below. Scoring reads them with a [] default, so an empty list
    # is harmless, and old jobs keep whatever they already stored.
    @field_validator("required_skills")
    @classmethod
    def _require_at_least_one_skill(cls, v: list[str]) -> list[str]:
        cleaned = [s.strip() for s in v if s and s.strip()]
        if not cleaned:
            raise ValueError("Enter at least one skill — spaces or commas alone are not a skill")
        return cleaned

    # The optional lists get the same tidy-up without the emptiness check: blank entries are
    # noise from a trailing comma, and they would otherwise be stored and later compared
    # against resume text as if someone had asked for a skill called "".
    @field_validator(
        "core_skills", "secondary_skills", "irrelevant_skills", "allowed_locations", "campus_allowed_branches"
    )
    @classmethod
    def _drop_blank_entries(cls, v: list[str]) -> list[str]:
        return [s.strip() for s in v if s and s.strip()]

    # A maximum of zero is not an empty band, it is a band of nothing — and it is the one
    # value that silently reverses what the field does. knockout.check_knockout declines
    # any candidate whose expected salary is above salary_band_max, so a max of 0 declines
    # everyone who states a salary at all, with the rejection reason pointing at a budget
    # of ₹0. `ge=0` on the column allows it and the min<=max rule below is satisfied by
    # 0<=0, so "0 to 0" passed every check there was.
    #
    # Only checked when a value is given: leaving the band unset is a real choice and means
    # no salary knockout at all, which is a different thing from setting the ceiling to 0.
    @field_validator("salary_band_max")
    @classmethod
    def _max_salary_positive(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v <= 0:
            raise ValueError(
                "Maximum salary must be greater than 0 — a maximum of 0 declines every "
                "candidate who states an expected salary"
            )
        return v

    @model_validator(mode="after")
    def _salary_band_ordered(self) -> "JobCreate":
        if (
            self.salary_band_min is not None
            and self.salary_band_max is not None
            and self.salary_band_min > self.salary_band_max
        ):
            raise ValueError("Minimum salary must not be greater than the maximum")
        return self

    @model_validator(mode="after")
    def _weights_sum_to_one(self) -> "JobCreate":
        total = (
            self.weight_skills
            + self.weight_experience
            + self.weight_education
            + self.weight_certifications
            + self.weight_communication
        )
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"Sub-score weights must sum to 1.0 (got {total:.2f})")
        return self

    @model_validator(mode="after")
    def _approve_above_decline(self) -> "JobCreate":
        # triage.bucket_for_score checks approve_threshold before decline_threshold, so if
        # approve_threshold <= decline_threshold the review bucket is unreachable — every
        # score lands in approved or declined and no candidate ever reaches human review.
        if self.approve_threshold <= self.decline_threshold:
            raise ValueError("approve_threshold must be greater than decline_threshold")
        return self


class JobOut(JobCreate):
    id: uuid.UUID
    archived: bool = False
    archived_reason: Optional[str] = None

    # Overrides the inherited check so reading is never gated on it.
    #
    # JobOut extends JobCreate for the field list, which means it inherits its validators
    # too — and jobs saved before those validators existed are already sitting in the
    # database with empty skill lists (the job in TYH-022 is one). Enforcing an input rule
    # on the way out would turn those rows into a 500 on the Jobs page: the bad job would
    # become unreadable and so unfixable, since Edit job has to load it first. Validation
    # belongs on the way in, which is where JobCreate and JobUpdate still do it.
    @field_validator("required_skills", "core_skills", "secondary_skills")
    @classmethod
    def _require_at_least_one_skill(cls, v: list[str]) -> list[str]:
        return v

    # Same reasoning, same reason: jobs saved with a 0 maximum before the rule existed are
    # already in the database (TYH-024 is a screenshot of one). Refusing to serialize them
    # would take the Jobs page down and make the bad job unreachable — including from Edit
    # job, which is where it gets corrected.
    @field_validator("salary_band_max")
    @classmethod
    def _max_salary_positive(cls, v: Optional[int]) -> Optional[int]:
        return v

    class Config:
        from_attributes = True


class JobUpdate(BaseModel):
    title: Optional[str] = None
    jd_text: Optional[str] = None
    required_skills: Optional[list[str]] = None
    level: Optional[JobLevel] = None
    work_mode: Optional[WorkMode] = None

    min_years_experience: Optional[float] = Field(default=None, ge=0)
    allowed_locations: Optional[list[str]] = None
    max_notice_period_days: Optional[int] = Field(default=None, ge=0)
    salary_band_min: Optional[int] = Field(default=None, ge=0)
    salary_band_max: Optional[int] = Field(default=None, ge=0)

    approve_threshold: Optional[int] = None
    decline_threshold: Optional[int] = None

    weight_skills: Optional[float] = None
    weight_experience: Optional[float] = None
    weight_education: Optional[float] = None
    weight_certifications: Optional[float] = None
    weight_communication: Optional[float] = None

    core_skills: Optional[list[str]] = None
    secondary_skills: Optional[list[str]] = None
    irrelevant_skills: Optional[list[str]] = None

    is_campus_drive: Optional[bool] = None
    campus_min_cgpa: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    campus_allowed_batches: Optional[list[int]] = None
    campus_allowed_branches: Optional[list[str]] = None
    campus_max_backlogs: Optional[int] = Field(default=None, ge=0)

    require_desktop_probe: Optional[bool] = None

    # salary_band_min/salary_band_max ordering isn't checked here — JobUpdate's fields are
    # all optional (partial updates), so only the final pair together (one possibly
    # just-changed, the other carried over from the existing job) can actually be judged;
    # see the merged-state check in jobs.py's update_job.
    @field_validator("title", "jd_text")
    @classmethod
    def _reject_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        stripped = v.strip()
        if not stripped:
            raise ValueError("must not be empty or whitespace-only")
        return stripped

    # Single-field, so unlike the min<=max ordering above this one can be judged here
    # without merging against the stored job.
    @field_validator("salary_band_max")
    @classmethod
    def _max_salary_positive(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and v <= 0:
            raise ValueError(
                "Maximum salary must be greater than 0 — a maximum of 0 declines every "
                "candidate who states an expected salary"
            )
        return v

    # Only when the field is actually being changed: None means "leave as it was", and an
    # edit that never touches required_skills must not be rejected for it. Sent explicitly,
    # though, it has to clear the same bar as creating the job — otherwise Edit job is a
    # way back into exactly the state this prevents. core_skills and secondary_skills are
    # optional now (see JobCreate), so they only get the blank-tidy below.
    @field_validator("required_skills")
    @classmethod
    def _require_at_least_one_skill(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return v
        cleaned = [s.strip() for s in v if s and s.strip()]
        if not cleaned:
            raise ValueError("Enter at least one skill — spaces or commas alone are not a skill")
        return cleaned

    @field_validator(
        "core_skills", "secondary_skills", "irrelevant_skills", "allowed_locations", "campus_allowed_branches"
    )
    @classmethod
    def _drop_blank_entries(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return v
        return [s.strip() for s in v if s and s.strip()]


class JobArchiveRequest(BaseModel):
    reason: str


class JobDeleteRequest(BaseModel):
    # Optional: a job that is already archived carries an archive reason of its own, and
    # the delete is confirmed in the UI either way. Only used when the delete has to
    # archive the job on the caller's behalf first.
    reason: Optional[str] = None


class JobSuggestRequest(BaseModel):
    title: str
    draft_jd_text: Optional[str] = None
    # The rest of the role's details, so the AI drafts a JD from ALL of them, not just the
    # title. Every field is optional — the endpoint degrades gracefully if the form sends a
    # partial set — but the frontend gates generation on the required ones being present.
    requirements_notes: Optional[str] = Field(default=None, max_length=4000)
    required_skills: list[str] = []
    level: Optional[JobLevel] = None
    work_mode: Optional[WorkMode] = None
    min_years_experience: Optional[float] = Field(default=None, ge=0)
    allowed_locations: list[str] = []
    max_notice_period_days: Optional[int] = Field(default=None, ge=0)


class JobSuggestResponse(BaseModel):
    jd_text: str
    required_skills: list[str]


class JobExtractRequest(BaseModel):
    # The full JD the recruiter pasted (or the text of an uploaded JD file). Capped so a
    # runaway paste can't be sent to the model; a real JD is well under this.
    jd_text: str = Field(min_length=1, max_length=20000)


class JobExtractResponse(BaseModel):
    # Every field optional: the model fills only what the JD actually stated, and the form
    # pre-fills only the fields that came back non-empty. Salary is returned in LPA (what the
    # form's inputs use), not rupees — the frontend converts on save as it always has.
    title: Optional[str] = None
    required_skills: list[str] = []
    secondary_skills: list[str] = []
    min_years_experience: Optional[float] = None
    level: Optional[JobLevel] = None
    work_mode: Optional[WorkMode] = None
    allowed_locations: list[str] = []
    max_notice_period_days: Optional[int] = None
    salary_min_lpa: Optional[float] = None
    salary_max_lpa: Optional[float] = None
