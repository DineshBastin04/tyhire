"use client";

import { useState, type FormEvent } from "react";
import { parseFieldErrors, postJson } from "@/lib/api";
import type { Job, JobLevel, WorkMode } from "@/lib/types";
import { getScoreLabel, STRICTNESS_PRESETS, type StrictnessKey } from "@/lib/scoreLabel";
import { lpaToRupees, rupeesToLpaInput } from "@/lib/salary";

type WeightCategory = "skills" | "experience" | "education" | "certifications" | "communication";

const WEIGHT_CATEGORIES: { key: WeightCategory; label: string }[] = [
  { key: "skills", label: "Skills" },
  { key: "experience", label: "Experience" },
  { key: "education", label: "Education" },
  { key: "certifications", label: "Certifications" },
  { key: "communication", label: "Communication" },
];

export interface JobPayload {
  title: string;
  jd_text: string;
  required_skills: string[];
  level: JobLevel;
  work_mode: WorkMode;
  min_years_experience: number | null;
  allowed_locations: string[];
  max_notice_period_days: number | null;
  salary_band_min: number | null;
  salary_band_max: number | null;
  approve_threshold: number;
  decline_threshold: number;
  weight_skills: number;
  weight_experience: number;
  weight_education: number;
  weight_certifications: number;
  weight_communication: number;
  secondary_skills: string[];
  is_campus_drive: boolean;
  campus_min_cgpa: number | null;
  campus_allowed_batches: number[];
  campus_allowed_branches: string[];
  campus_max_backlogs: number | null;
  require_desktop_probe: boolean;
}

interface SuggestResponse {
  jd_text: string;
  required_skills: string[];
}

interface ExtractResponse {
  title: string | null;
  required_skills: string[];
  secondary_skills: string[];
  min_years_experience: number | null;
  level: JobLevel | null;
  work_mode: WorkMode | null;
  allowed_locations: string[];
  max_notice_period_days: number | null;
  salary_min_lpa: number | null;
  salary_max_lpa: number | null;
}

function matchingStrictness(approve: number, decline: number): StrictnessKey {
  const match = Object.entries(STRICTNESS_PRESETS).find(
    ([, preset]) => preset.approve === approve && preset.decline === decline
  );
  return (match?.[0] as StrictnessKey) ?? "custom";
}

/** Relative sliders, not percentages HR has to hand-balance — always scaled to sum to 1.0
 * before being sent to the API, so it's never possible to submit an invalid combination. */
function normalizeWeights(
  skills: number,
  experience: number,
  education: number,
  certifications: number,
  communication: number
) {
  const total = skills + experience + education + certifications + communication;
  if (total <= 0) {
    return {
      weight_skills: 0.2,
      weight_experience: 0.2,
      weight_education: 0.2,
      weight_certifications: 0.2,
      weight_communication: 0.2,
    };
  }
  return {
    weight_skills: skills / total,
    weight_experience: experience / total,
    weight_education: education / total,
    weight_certifications: certifications / total,
    weight_communication: communication / total,
  };
}

type Priorities = Record<WeightCategory, boolean>;

const NO_PRIORITIES: Priorities = {
  skills: false,
  experience: false,
  education: false,
  certifications: false,
  communication: false,
};

function rawUnitsFromPriorities(priorities: Priorities): Record<WeightCategory, number> {
  return {
    skills: priorities.skills ? 2 : 1,
    experience: priorities.experience ? 2 : 1,
    education: priorities.education ? 2 : 1,
    certifications: priorities.certifications ? 2 : 1,
    communication: priorities.communication ? 2 : 1,
  };
}

function weightsFromPriorities(priorities: Priorities) {
  const units = rawUnitsFromPriorities(priorities);
  return normalizeWeights(
    units.skills,
    units.experience,
    units.education,
    units.certifications,
    units.communication
  );
}

function matchingPriorities(
  skills: number,
  experience: number,
  education: number,
  certifications: number,
  communication: number
): Priorities | null {
  for (let mask = 0; mask < 32; mask++) {
    const candidate: Priorities = {
      skills: !!(mask & 1),
      experience: !!(mask & 2),
      education: !!(mask & 4),
      certifications: !!(mask & 8),
      communication: !!(mask & 16),
    };
    const w = weightsFromPriorities(candidate);
    if (
      Math.abs(w.weight_skills - skills) < 0.01 &&
      Math.abs(w.weight_experience - experience) < 0.01 &&
      Math.abs(w.weight_education - education) < 0.01 &&
      Math.abs(w.weight_certifications - certifications) < 0.01 &&
      Math.abs(w.weight_communication - communication) < 0.01
    ) {
      return candidate;
    }
  }
  return null;
}

function formatNormalizedWeights(
  skills: number,
  experience: number,
  education: number,
  certifications: number,
  communication: number
): string {
  const w = normalizeWeights(skills, experience, education, certifications, communication);
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  return (
    `Skills ${pct(w.weight_skills)} · Experience ${pct(w.weight_experience)} · ` +
    `Education ${pct(w.weight_education)} · Certs ${pct(w.weight_certifications)} · ` +
    `Comm ${pct(w.weight_communication)}`
  );
}

export default function JobForm({
  defaultValues,
  onSubmit,
  onCancel,
  submitLabel,
}: {
  defaultValues?: Job;
  onSubmit: (payload: JobPayload) => Promise<void>;
  onCancel?: () => void;
  submitLabel: string;
}) {
  const [submitting, setSubmitting] = useState(false);
  // Reserved for problems that belong to the whole form — a network failure, or a
  // model-level API rule with no single field to sit under. Anything that is about one
  // field goes in fieldErrors and is rendered beneath that field instead.
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  // Kept apart from both: a failed AI draft is not a validation problem, and showing it in
  // the form-level slot put "could not generate a suggestion" at the foot of a long form,
  // nowhere near the button that had just been pressed.
  const [suggestError, setSuggestError] = useState<string | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  // "Paste a JD to auto-fill" box at the top — the reverse of Suggest: read a JD the
  // recruiter already has and populate the structured fields from it.
  const [extractText, setExtractText] = useState("");
  const [extracting, setExtracting] = useState(false);
  const [extractNote, setExtractNote] = useState<string | null>(null);
  const [extractError, setExtractError] = useState<string | null>(null);

  const [title, setTitle] = useState(defaultValues?.title ?? "");
  const [jdText, setJdText] = useState(defaultValues?.jd_text ?? "");
  // Free-text requirements the AI builds the JD around, alongside the structured fields
  // below. A drafting aid only — not persisted on the job itself.
  const [requirementsNotes, setRequirementsNotes] = useState("");
  const [requiredSkills, setRequiredSkills] = useState(
    (defaultValues?.required_skills ?? []).join(", ")
  );
  // One optional "good-to-have" list. The old Core/Mandatory and Irrelevant inputs were
  // dropped — Core duplicated required_skills, and the job's irrelevant list was never read
  // by scoring (the irrelevant-skills penalty comes from the model spotting junk on the
  // résumé itself, not from matching this list).
  const [secondarySkills, setSecondarySkills] = useState(
    (defaultValues?.secondary_skills ?? []).join(", ")
  );
  const [level, setLevel] = useState<JobLevel>(defaultValues?.level ?? "experienced");
  const [workMode, setWorkMode] = useState<WorkMode>(defaultValues?.work_mode ?? "onsite");
  const [minYears, setMinYears] = useState(
    defaultValues?.min_years_experience != null ? String(defaultValues.min_years_experience) : ""
  );
  const [allowedLocations, setAllowedLocations] = useState(
    (defaultValues?.allowed_locations ?? []).join(", ")
  );
  const [maxNoticeDays, setMaxNoticeDays] = useState(
    defaultValues?.max_notice_period_days != null ? String(defaultValues.max_notice_period_days) : ""
  );
  // Held as the lakhs figure that is typed and shown; converted to rupees on submit.
  const [salaryMin, setSalaryMin] = useState(rupeesToLpaInput(defaultValues?.salary_band_min));
  const [salaryMax, setSalaryMax] = useState(rupeesToLpaInput(defaultValues?.salary_band_max));

  // Checked live rather than on submit, so a band entered the wrong way round is flagged at
  // the field while the user is still looking at it. lpaToRupees returns null for blank or
  // unparseable input, so this fires only when both ends are real figures — a half-filled
  // band is incomplete, not contradictory, and `required` already covers that case.
  const salaryMinRupees = lpaToRupees(salaryMin);
  const salaryMaxRupees = lpaToRupees(salaryMax);
  const salaryOrderInvalid =
    salaryMinRupees !== null && salaryMaxRupees !== null && salaryMinRupees > salaryMaxRupees;
  // A maximum of 0 is the one entry that inverts the field's meaning: the max is the
  // eligibility ceiling, so 0 knocks out every candidate who states a salary. `required`
  // and min={0} both accept it, and 0 is not greater than 0, so the ordering rule above
  // never fired either. The minimum is deliberately not held to this — only the maximum
  // drives the knockout, so a band of "0 to 8" reads as "up to 8 LPA" and is a real band.
  const salaryMaxZero = salaryMaxRupees !== null && salaryMaxRupees <= 0;
  const salaryBandInvalid = salaryOrderInvalid || salaryMaxZero;

  /**
   * One message per skills field, from whichever source has something to say.
   *
   * There are two: a live check while typing, and whatever the last submit produced. They
   * are the same message, so they share a slot — showing both would stack two identical
   * red lines under one input. The live check stays silent until something has been typed,
   * because an untouched field is incomplete rather than wrong and `required` already
   * covers that with the browser's own message.
   */
  function skillsError(key: string, isEmpty: boolean, raw: string): string | undefined {
    if (fieldErrors[key]) return fieldErrors[key];
    return isEmpty && raw.length > 0 ? SKILLS_MESSAGE : undefined;
  }

  // The browser's `required` attribute only asks whether the box is non-empty, and a space
  // is non-empty — so " " satisfied it, splitList then trimmed that away to nothing, and
  // the job saved with no mandatory skills at all. Checked against what the field will
  // actually produce rather than against the raw text, so a lone comma (",") and a trailing
  // one ("Python,") are judged the same way the payload will be.
  const requiredSkillsEmpty = splitList(requiredSkills).length === 0;

  // Campus fields
  const [isCampusDrive, setIsCampusDrive] = useState(defaultValues?.is_campus_drive ?? false);
  const [campusMinCgpa, setCampusMinCgpa] = useState(
    defaultValues?.campus_min_cgpa != null ? String(defaultValues.campus_min_cgpa) : ""
  );
  const [campusAllowedBatches, setCampusAllowedBatches] = useState(
    (defaultValues?.campus_allowed_batches ?? []).join(", ")
  );
  const [campusAllowedBranches, setCampusAllowedBranches] = useState(
    (defaultValues?.campus_allowed_branches ?? []).join(", ")
  );
  const [campusMaxBacklogs, setCampusMaxBacklogs] = useState(
    defaultValues?.campus_max_backlogs != null ? String(defaultValues.campus_max_backlogs) : ""
  );

  // 5 weights
  const [weightSkills, setWeightSkills] = useState(defaultValues?.weight_skills ?? 0.2);
  const [weightExperience, setWeightExperience] = useState(defaultValues?.weight_experience ?? 0.2);
  const [weightEducation, setWeightEducation] = useState(defaultValues?.weight_education ?? 0.2);
  const [weightCertifications, setWeightCertifications] = useState(
    defaultValues?.weight_certifications ?? 0.2
  );
  const [weightCommunication, setWeightCommunication] = useState(
    defaultValues?.weight_communication ?? 0.2
  );

  const initialPriorities = defaultValues
    ? matchingPriorities(
        defaultValues.weight_skills,
        defaultValues.weight_experience,
        defaultValues.weight_education,
        defaultValues.weight_certifications,
        defaultValues.weight_communication ?? 0.2
      )
    : NO_PRIORITIES;
  const [priorities, setPriorities] = useState<Priorities>(initialPriorities ?? NO_PRIORITIES);
  const [useCustomWeights, setUseCustomWeights] = useState(defaultValues ? initialPriorities === null : false);
  const [requireDesktopProbe, setRequireDesktopProbe] = useState(
    defaultValues?.require_desktop_probe ?? false
  );
  const [strictness, setStrictness] = useState<StrictnessKey>(
    defaultValues
      ? matchingStrictness(defaultValues.approve_threshold, defaultValues.decline_threshold)
      : "balanced"
  );
  const [approveThreshold, setApproveThreshold] = useState<number>(
    defaultValues?.approve_threshold ?? STRICTNESS_PRESETS.balanced.approve
  );
  const [declineThreshold, setDeclineThreshold] = useState<number>(
    defaultValues?.decline_threshold ?? STRICTNESS_PRESETS.balanced.decline
  );

  // Plain-English list of the HARD knockout filters the current form will apply — a
  // candidate who matches any of these is auto-declined before the AI fit score is ever
  // looked at (backend services/knockout.py). Built live from the eligibility fields so HR
  // sees exactly what they're gating on. Mirrors the real rules precisely: only the salary
  // MAX is a gate (not the min), location is skipped entirely for remote roles, and a
  // minimum of 0 years / 0 LPA is "no filter" rather than a filter that catches everyone.
  const knockoutGates: string[] = [];
  const minYearsNum = minYears.trim() ? Number(minYears) : null;
  if (minYearsNum != null && !isNaN(minYearsNum) && minYearsNum > 0) {
    knockoutGates.push(`Has less than ${minYearsNum} years of experience`);
  }
  const previewLocations = splitList(allowedLocations);
  if (workMode !== "remote" && previewLocations.length > 0) {
    knockoutGates.push(`Is based outside ${previewLocations.join(", ")}`);
  }
  const noticeNum = maxNoticeDays.trim() ? Number(maxNoticeDays) : null;
  if (noticeNum != null && !isNaN(noticeNum)) {
    knockoutGates.push(`Needs more than ${noticeNum} days’ notice to join`);
  }
  if (salaryMaxRupees != null && salaryMaxRupees > 0) {
    knockoutGates.push(`Expects more than ${salaryMax} LPA`);
  }
  if (isCampusDrive) {
    const cgpaNum = campusMinCgpa.trim() ? Number(campusMinCgpa) : null;
    if (cgpaNum != null && !isNaN(cgpaNum)) {
      knockoutGates.push(`Campus — CGPA/score below ${cgpaNum}`);
    }
    const batches = splitList(campusAllowedBatches);
    if (batches.length > 0) knockoutGates.push(`Campus — graduated outside ${batches.join(", ")}`);
    const branches = splitList(campusAllowedBranches);
    if (branches.length > 0) knockoutGates.push(`Campus — studied outside ${branches.join(", ")}`);
    const backlogsNum = campusMaxBacklogs.trim() ? Number(campusMaxBacklogs) : null;
    if (backlogsNum != null && !isNaN(backlogsNum)) {
      knockoutGates.push(`Campus — more than ${backlogsNum} standing backlog${backlogsNum === 1 ? "" : "s"}`);
    }
  }

  function handleStrictnessChange(key: StrictnessKey) {
    setStrictness(key);
    if (key !== "custom") {
      setApproveThreshold(STRICTNESS_PRESETS[key].approve);
      setDeclineThreshold(STRICTNESS_PRESETS[key].decline);
    }
  }

  function handleApproveThresholdChange(value: number) {
    setApproveThreshold(Math.max(value, declineThreshold + 1));
  }
  function handleDeclineThresholdChange(value: number) {
    setDeclineThreshold(Math.min(value, approveThreshold - 1));
  }

  function applyWeights(w: ReturnType<typeof weightsFromPriorities>) {
    setWeightSkills(w.weight_skills);
    setWeightExperience(w.weight_experience);
    setWeightEducation(w.weight_education);
    setWeightCertifications(w.weight_certifications);
    setWeightCommunication(w.weight_communication);
  }

  function handlePriorityToggle(category: WeightCategory) {
    const next = { ...priorities, [category]: !priorities[category] };
    setPriorities(next);
    applyWeights(weightsFromPriorities(next));
  }

  function handleCustomWeightsToggle(next: boolean) {
    setUseCustomWeights(next);
    if (!next) {
      applyWeights(weightsFromPriorities(priorities));
    }
  }

  async function handleExtract() {
    if (!extractText.trim()) {
      setExtractError("Paste a job description first.");
      return;
    }
    setExtractError(null);
    setExtractNote(null);
    setExtracting(true);
    try {
      const r = await postJson<ExtractResponse>("/jobs/extract", { jd_text: extractText });
      // Only ever fill FROM what the model actually found — an empty list or null is left
      // alone, never used to blank out a field the recruiter has already typed. So clicking
      // this adds detail, it can't erase work.
      const filled: string[] = [];
      if (r.title) {
        setTitle(r.title);
        filled.push("title");
      }
      if (r.required_skills?.length) {
        setRequiredSkills(r.required_skills.join(", "));
        filled.push("required skills");
      }
      if (r.secondary_skills?.length) {
        setSecondarySkills(r.secondary_skills.join(", "));
        filled.push("good-to-have skills");
      }
      if (r.min_years_experience != null) {
        setMinYears(String(r.min_years_experience));
        filled.push("min experience");
      }
      if (r.level) {
        setLevel(r.level);
        filled.push("level");
      }
      if (r.work_mode) {
        setWorkMode(r.work_mode);
        filled.push("work mode");
      }
      if (r.allowed_locations?.length) {
        setAllowedLocations(r.allowed_locations.join(", "));
        filled.push("locations");
      }
      if (r.max_notice_period_days != null) {
        setMaxNoticeDays(String(r.max_notice_period_days));
        filled.push("notice period");
      }
      if (r.salary_min_lpa != null) setSalaryMin(String(r.salary_min_lpa));
      if (r.salary_max_lpa != null) setSalaryMax(String(r.salary_max_lpa));
      if (r.salary_min_lpa != null || r.salary_max_lpa != null) filled.push("salary");
      // The pasted JD is also the text candidates get scored against — drop it into the JD
      // box too, but only if that box is still empty so a JD already written isn't replaced.
      if (!jdText.trim()) {
        setJdText(extractText.trim());
        filled.push("job description");
      }
      // Whatever was just filled is no longer "missing" — clear stale red marks.
      setFieldErrors({});
      setExtractNote(
        filled.length === 0
          ? "Couldn't read any fields from that text — fill the form in by hand below."
          : `Auto-filled: ${filled.join(", ")}. Review everything below before saving.`
      );
    } catch {
      setExtractError(
        "Could not read that job description right now — try again, or fill the form in by hand."
      );
    } finally {
      setExtracting(false);
    }
  }

  async function handleSuggest() {
    // The JD is now built from the role details, not the title alone — so the details that
    // drive it must be present before we generate. Each message lands under its own field.
    const need: Record<string, string> = {};
    if (!title.trim()) {
      need.title = "Enter a job title first — the JD is built from the details here.";
    }
    if (requiredSkillsEmpty) {
      need.required_skills = "Add the required skills first — the JD is built from them.";
    }
    if (!minYears.trim()) {
      need.min_years_experience = "Enter the minimum years of experience first.";
    }
    if (!maxNoticeDays.trim()) {
      need.max_notice_period_days = "Enter the max notice period first.";
    }
    if (Object.keys(need).length > 0) {
      setFieldErrors((prev) => ({ ...prev, ...need }));
      setSuggestError("Fill in the required details above, then generate the JD from them.");
      focusFirstError(need);
      return;
    }

    setSuggestError(null);
    setSuggesting(true);
    try {
      const result = await postJson<SuggestResponse>("/jobs/suggest", {
        title,
        draft_jd_text: jdText.trim() || null,
        requirements_notes: requirementsNotes.trim() || null,
        required_skills: splitList(requiredSkills),
        level,
        work_mode: workMode,
        min_years_experience: minYears ? Number(minYears) : null,
        allowed_locations: splitList(allowedLocations),
        max_notice_period_days: maxNoticeDays ? Number(maxNoticeDays) : null,
      });
      setJdText(result.jd_text);
      setRequiredSkills(result.required_skills.join(", "));
      setFieldErrors((prev) => ({ ...prev, jd_text: "", required_skills: "" }));
    } catch {
      setSuggestError("Could not generate a suggestion right now — try again in a moment.");
    } finally {
      setSuggesting(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSuggestError(null);

    // Everything checkable without the API, gathered in one pass and attached to the field
    // it belongs to. Checked here as well as by the API because the API's 422 names raw
    // columns ("jd_text") and raw units (salary in rupees, not the LPA on screen) — so
    // where the answer is already known, the request is simply never made.
    const problems: Record<string, string> = {};
    if (!title.trim()) {
      // `required` on the input only asks whether the box is non-empty, and a space is
      // non-empty — so a title of " " sailed past it and came back as a 422.
      problems.title = "Enter a job title — spaces on their own aren't a title.";
    }
    if (!jdText.trim()) {
      problems.jd_text =
        "Paste a job description, or use Suggest with AI to draft one from the title.";
    }
    if (requiredSkillsEmpty) problems.required_skills = SKILLS_MESSAGE;
    if (salaryMaxZero) {
      problems.salary_band_max =
        "Maximum must be more than 0 LPA — a maximum of 0 knocks out every candidate who states an expected salary.";
    } else if (salaryOrderInvalid) {
      problems.salary_band_max = "Maximum must be at least the minimum.";
    }

    if (Object.keys(problems).length > 0) {
      setFieldErrors(problems);
      focusFirstError(problems);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);
    try {
      await onSubmit({
        title,
        jd_text: jdText,
        required_skills: splitList(requiredSkills),
        secondary_skills: splitList(secondarySkills),
        level,
        work_mode: workMode,
        min_years_experience: minYears ? Number(minYears) : null,
        allowed_locations: splitList(allowedLocations),
        max_notice_period_days: maxNoticeDays ? Number(maxNoticeDays) : null,
        salary_band_min: lpaToRupees(salaryMin),
        salary_band_max: lpaToRupees(salaryMax),
        approve_threshold: approveThreshold,
        decline_threshold: declineThreshold,
        ...normalizeWeights(
          weightSkills,
          weightExperience,
          weightEducation,
          weightCertifications,
          weightCommunication
        ),
        is_campus_drive: isCampusDrive,
        campus_min_cgpa: campusMinCgpa ? Number(campusMinCgpa) : null,
        campus_allowed_batches: splitList(campusAllowedBatches).map(Number).filter((n) => !isNaN(n)),
        campus_allowed_branches: splitList(campusAllowedBranches),
        campus_max_backlogs: campusMaxBacklogs ? Number(campusMaxBacklogs) : null,
        require_desktop_probe: requireDesktopProbe,
      });
    } catch (err) {
      // A 422 the local checks did not anticipate still lands on the right field rather
      // than at the foot of the form. Whatever has no field — a whole-payload rule — and
      // anything that is not a 422 at all keeps the form-level slot.
      const { fields, general } = parseFieldErrors(err);
      if (Object.keys(fields).length > 0) {
        setFieldErrors(fields);
        focusFirstError(fields);
      }
      if (general.length > 0) setError(general.join("\n"));
      else if (Object.keys(fields).length === 0) {
        setError(err instanceof Error ? err.message : "Failed to save job");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <p className="text-xs text-zinc-500">
        <span className="text-red-600" aria-hidden="true">
          *
        </span>{" "}
        required. Every other field can be left exactly as it is.
      </p>

      {/* Reverse of "Suggest with AI": paste a JD you already have and let the model fill the
        * structured fields below from it. Placed first because it's an alternative to typing
        * the whole form by hand — do this, then review. It only ever fills from what the JD
        * states, so it adds detail and never blanks out something already entered. */}
      <div className="space-y-2 rounded-md border border-violet-200 bg-violet-50/50 p-3">
        <p className="text-xs font-semibold text-violet-900 uppercase tracking-wide">
          Have a JD already? Auto-fill the form
        </p>
        <p className="text-xs text-zinc-600">
          Paste an existing job description and the AI reads the skills, experience, work mode,
          locations, notice period and salary out of it into the fields below — then review and
          adjust. Leave this empty to fill the form in by hand.
        </p>
        <textarea
          rows={4}
          value={extractText}
          onChange={(e) => {
            setExtractText(e.target.value);
            if (extractError) setExtractError(null);
          }}
          className="input bg-surface"
          placeholder="Paste the full job description here…"
        />
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={handleExtract}
            disabled={extracting || !extractText.trim()}
            className="btn-outline text-xs px-3 py-1.5 disabled:opacity-40"
          >
            {extracting ? "Reading…" : "Auto-fill form from this JD"}
          </button>
        </div>
        {extractError ? (
          <p className="text-sm font-medium text-red-600" role="alert">
            {extractError}
          </p>
        ) : extractNote ? (
          <p className="text-xs font-medium text-violet-800" role="status">
            {extractNote}
          </p>
        ) : null}
      </div>

      <Field label="Title" required error={fieldErrors.title}>
        <input
          required
          data-field="title"
          value={title}
          onChange={(e) => {
            setTitle(e.target.value);
            // Cleared as soon as it is being corrected, so the message does not sit there
            // contradicting what is now in the box.
            if (fieldErrors.title) setFieldErrors((p) => ({ ...p, title: "" }));
          }}
          aria-invalid={!!fieldErrors.title}
          className={`input ${fieldErrors.title ? "border-red-500" : ""}`}
        />
      </Field>

      <div className="space-y-3 rounded-md border border-zinc-200 p-3 bg-zinc-50/50">
        <p className="text-xs font-semibold text-zinc-700 uppercase tracking-wide">
          Skills
        </p>
        <Field
          label="Required / must-have skills (comma-separated)"
          required
          error={skillsError("required_skills", requiredSkillsEmpty, requiredSkills)}
        >
          <input
            required
            data-field="required_skills"
            value={requiredSkills}
            onChange={(e) => {
              setRequiredSkills(e.target.value);
              if (fieldErrors.required_skills) setFieldErrors((p) => ({ ...p, required_skills: "" }));
            }}
            aria-invalid={!!skillsError("required_skills", requiredSkillsEmpty, requiredSkills)}
            className={`input bg-surface ${
              skillsError("required_skills", requiredSkillsEmpty, requiredSkills) ? "border-red-500" : ""
            }`}
            placeholder="Python, AWS, PostgreSQL"
          />
          <p className="text-xs text-zinc-500 mt-1">
            What candidates are scored against — also drives the interview questions and the
            phone screen.
          </p>
        </Field>
        <Field label="Good-to-have skills (comma-separated)">
          <input
            data-field="secondary_skills"
            value={secondarySkills}
            onChange={(e) => setSecondarySkills(e.target.value)}
            className="input bg-surface"
            placeholder="Redis, Kubernetes, GraphQL"
          />
          <p className="text-xs text-zinc-500 mt-1">
            Optional. A plus, not a requirement — candidates aren&apos;t penalized for missing these.
          </p>
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Field label="Level" required>
          <select
            required
            value={level}
            onChange={(e) => setLevel(e.target.value as JobLevel)}
            className="input"
          >
            <option value="experienced">Experienced</option>
            <option value="fresher">Fresher / entry-level</option>
          </select>
          <p className="text-xs text-zinc-500 mt-1">
            Freshers are scored on education, projects and internships instead of work history.
          </p>
        </Field>
        <Field label="Work mode" required>
          <select
            required
            value={workMode}
            onChange={(e) => setWorkMode(e.target.value as WorkMode)}
            className="input"
          >
            <option value="onsite">On-site</option>
            <option value="hybrid">Hybrid</option>
            <option value="remote">Remote</option>
          </select>
          <p className="text-xs text-zinc-500 mt-1">
            Remote roles skip the location eligibility check below entirely.
          </p>
        </Field>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Field label="Min years experience (eligibility requirement)" required>
          <input
            required
            type="number"
            min={0}
            // Without a step, a number input steps by 1 and the browser rejects anything
            // between — "Please enter a valid value. The two nearest valid values are 1
            // and 2." Half-years are ordinary in hiring, and the candidate's own
            // experience is measured to one decimal, so the threshold has to be able to
            // meet it. Matches the salary inputs, which already take decimals.
            step="any"
            value={minYears}
            onChange={(e) => setMinYears(e.target.value)}
            className="input"
            data-field="min_years_experience"
            placeholder="0 if there is no minimum"
          />
          <p className="text-xs text-zinc-500 mt-1">
            Decimals welcome — 1.5 means a year and six months.
          </p>
        </Field>
        <Field label="Allowed locations (eligibility requirement)">
          <input
            value={allowedLocations}
            onChange={(e) => setAllowedLocations(e.target.value)}
            className="input"
            placeholder="Bangalore, Chennai"
          />
        </Field>
        <Field label="Max notice period, days (eligibility requirement)" required>
          <input
            required
            type="number"
            min={0}
            value={maxNoticeDays}
            onChange={(e) => setMaxNoticeDays(e.target.value)}
            className="input"
            data-field="max_notice_period_days"
            placeholder="e.g. 90"
          />
        </Field>
        <Field label="Salary band in LPA (eligibility requirement on max)" required>
          <div className="flex items-center gap-2">
            {/* step="any" rather than a fixed step: with step="0.1" the browser rejects
              * 5.55 outright, and the whole point here is that any decimal is accepted. */}
            <input
              required
              type="number"
              min={0}
              step="any"
              value={salaryMin}
              onChange={(e) => setSalaryMin(e.target.value)}
              aria-invalid={salaryBandInvalid}
              className={`input ${salaryBandInvalid ? "border-red-500" : ""}`}
              placeholder="Min, e.g. 5"
            />
            <span className="shrink-0 text-xs text-zinc-500">to</span>
            <input
              required
              type="number"
              min={0}
              step="any"
              value={salaryMax}
              data-field="salary_band_max"
              onChange={(e) => {
                setSalaryMax(e.target.value);
                if (fieldErrors.salary_band_max) setFieldErrors((p) => ({ ...p, salary_band_max: "" }));
              }}
              aria-invalid={salaryBandInvalid}
              className={`input ${salaryBandInvalid ? "border-red-500" : ""}`}
              placeholder="Max, e.g. 10.5"
            />
            <span className="shrink-0 text-xs font-medium text-zinc-600">LPA</span>
          </div>
          {/* role="alert" so a screen reader announces it when it appears, rather than
            * leaving the mistake visible only to someone looking at that part of the page. */}
          {salaryMaxZero ? (
            <p className="text-sm font-medium text-red-600 mt-1" role="alert">
              Maximum must be more than 0 LPA — a maximum of 0 knocks out every candidate who
              states an expected salary.
            </p>
          ) : salaryOrderInvalid ? (
            <p className="text-sm font-medium text-red-600 mt-1" role="alert">
              Maximum must be at least the minimum — {salaryMin} LPA down to {salaryMax} LPA is
              the wrong way round.
            </p>
          ) : fieldErrors.salary_band_max || fieldErrors.salary_band_min ? (
            // Whatever the API objected to that the two live checks above did not predict.
            <p className="text-sm font-medium text-red-600 mt-1" role="alert">
              {fieldErrors.salary_band_max || fieldErrors.salary_band_min}
            </p>
          ) : null}
          <p className="text-xs text-zinc-500 mt-1">
            Lakhs per annum, decimals welcome — 5.5 to 11.3 means ₹5,50,000 to ₹11,30,000.
            Candidates whose expected salary is above the max are knocked out.
          </p>
        </Field>
      </div>

      {/* Live summary of the hard knockout filters built from the eligibility fields above
        * (and the campus cutoffs, if enabled). These auto-decline a candidate BEFORE the AI
        * fit score is considered — so this is the answer to "why was everyone rejected?". */}
      <div className="rounded-md border border-amber-200 bg-amber-50/60 p-3">
        <p className="text-xs font-semibold text-amber-900 uppercase tracking-wide mb-1.5">
          Who gets auto-declined
        </p>
        {knockoutGates.length === 0 ? (
          <p className="text-xs text-zinc-600">
            No hard filters set yet — every candidate will be scored on fit and bucketed into
            approve / review / decline, with none auto-declined on eligibility. Fill in the
            minimum experience, locations, notice period or salary above to add filters.
          </p>
        ) : (
          <>
            <p className="text-xs text-zinc-700 mb-1.5">
              A candidate is <strong>auto-declined before scoring</strong> if they match any of
              these:
            </p>
            <ul className="space-y-1">
              {knockoutGates.map((gate, i) => (
                <li key={i} className="flex items-start gap-2 text-xs text-zinc-800">
                  <span className="mt-0.5 text-amber-700" aria-hidden="true">
                    ✕
                  </span>
                  <span>{gate}</span>
                </li>
              ))}
            </ul>
            <p className="text-[11px] text-zinc-500 mt-2 leading-relaxed">
              The notice-period and salary filters only apply once a candidate&apos;s own figure
              is known (from their résumé or entered by HR). Remote roles ignore location
              entirely. Everyone who clears these filters is then scored on fit.
            </p>
          </>
        )}
      </div>

      {/* Job description — placed AFTER the role details on purpose, so HR fills in the
        * title, skills, experience, work mode, locations and notice period first, then
        * generates a JD built from ALL of them (not just the title). */}
      <div className="space-y-3 rounded-md border border-emerald-200 bg-emerald-50/40 p-3">
        <p className="text-xs font-semibold text-emerald-900 uppercase tracking-wide">
          Job description
        </p>
        <Field label="Key responsibilities & requirements (notes for the AI draft)">
          <textarea
            rows={3}
            value={requirementsNotes}
            onChange={(e) => setRequirementsNotes(e.target.value)}
            className="input bg-surface"
            placeholder="e.g. Owns the payments service end to end; must have led a small team; fintech domain a plus."
          />
          <p className="text-xs text-zinc-500 mt-1">
            Optional. The AI builds the JD from the title, skills, experience, work mode,
            locations and notice period above — add anything extra here.
          </p>
        </Field>
        <Field label="Job description" required error={fieldErrors.jd_text}>
          <div className="flex items-center justify-between mb-1">
            <span className="text-xs text-zinc-500">
              Fill in the details above, then generate the JD from them — or paste your own.
            </span>
            <button
              type="button"
              onClick={handleSuggest}
              disabled={suggesting}
              className="btn-outline text-xs px-2 py-1 disabled:opacity-40"
            >
              {suggesting
                ? "Generating…"
                : jdText.trim()
                  ? "Regenerate from details"
                  : "Generate JD from details"}
            </button>
          </div>
          {/* Beside the button that failed, not at the foot of the form. */}
          {suggestError ? (
            <p className="text-sm font-medium text-red-600 mb-1" role="alert">
              {suggestError}
            </p>
          ) : null}
          <textarea
            required
            data-field="jd_text"
            rows={6}
            value={jdText}
            onChange={(e) => {
              setJdText(e.target.value);
              if (fieldErrors.jd_text) setFieldErrors((p) => ({ ...p, jd_text: "" }));
            }}
            aria-invalid={!!fieldErrors.jd_text}
            className={`input bg-surface ${fieldErrors.jd_text ? "border-red-500" : ""}`}
            placeholder="Paste the JD here — this is what candidates are scored against."
          />
        </Field>
      </div>

      {/* Campus Drive Section */}
      <div className="rounded-md border border-indigo-200 bg-indigo-50/40 p-3 space-y-3">
        <label className="flex items-center gap-2 text-sm font-semibold text-indigo-900 cursor-pointer">
          <input
            type="checkbox"
            checked={isCampusDrive}
            onChange={(e) => setIsCampusDrive(e.target.checked)}
            className="accent-indigo-600 rounded"
          />
          Enable Campus Recruitment / College Hiring Mode
        </label>
        {isCampusDrive && (
          <div className="grid grid-cols-2 gap-3 pt-2 border-t border-indigo-100">
            <Field label="Minimum CGPA / Percentage Cutoff">
              <input
                type="number"
                step="0.1"
                min={0}
                max={100}
                value={campusMinCgpa}
                onChange={(e) => setCampusMinCgpa(e.target.value)}
                className="input bg-surface text-xs"
                placeholder="e.g. 7.5 (or 70%)"
              />
            </Field>
            <Field label="Max Allowable Standing Backlogs">
              <input
                type="number"
                min={0}
                value={campusMaxBacklogs}
                onChange={(e) => setCampusMaxBacklogs(e.target.value)}
                className="input bg-surface text-xs"
                placeholder="e.g. 0"
              />
            </Field>
            <Field label="Eligible Passing Batches (comma-separated)">
              <input
                value={campusAllowedBatches}
                onChange={(e) => setCampusAllowedBatches(e.target.value)}
                className="input bg-surface text-xs"
                placeholder="2025, 2026"
              />
            </Field>
            <Field label="Eligible Degrees / Branches (comma-separated)">
              <input
                value={campusAllowedBranches}
                onChange={(e) => setCampusAllowedBranches(e.target.value)}
                className="input bg-surface text-xs"
                placeholder="CSE, IT, ECE, EEE"
              />
            </Field>
          </div>
        )}
      </div>

      <Field label="Fit-score priorities (5 Categories)">
        {!useCustomWeights ? (
          <>
            <div className="grid grid-cols-3 gap-2">
              {WEIGHT_CATEGORIES.map(({ key, label }) => (
                <label key={key} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={priorities[key]}
                    onChange={() => handlePriorityToggle(key)}
                  />
                  {label}
                </label>
              ))}
            </div>
            <p className="text-xs text-zinc-600 mt-2">
              Check any combination to weight the AI&apos;s fit score toward it — leave all
              unchecked for equal weights. Right now that works out to:{" "}
              {formatNormalizedWeights(
                weightSkills,
                weightExperience,
                weightEducation,
                weightCertifications,
                weightCommunication
              )}.
            </p>
          </>
        ) : (
          <div className="space-y-3 rounded-md border border-blue-200 bg-blue-50 p-3">
            <div className="grid grid-cols-2 gap-3">
              <WeightField label="Skills" value={weightSkills} onChange={setWeightSkills} />
              <WeightField label="Experience" value={weightExperience} onChange={setWeightExperience} />
              <WeightField label="Education" value={weightEducation} onChange={setWeightEducation} />
              <WeightField
                label="Certifications"
                value={weightCertifications}
                onChange={setWeightCertifications}
              />
              <WeightField
                label="Communication"
                value={weightCommunication}
                onChange={setWeightCommunication}
              />
            </div>
            <p className="text-xs text-zinc-600">
              Relative weights scaled automatically to sum to 100%:{" "}
              {formatNormalizedWeights(
                weightSkills,
                weightExperience,
                weightEducation,
                weightCertifications,
                weightCommunication
              )}.
            </p>
          </div>
        )}
        <button
          type="button"
          onClick={() => handleCustomWeightsToggle(!useCustomWeights)}
          className="text-xs text-blue-700 underline mt-2"
        >
          {useCustomWeights ? "Use priority checkboxes instead" : "Fine-tune with custom weights"}
        </button>
      </Field>

      <Field label="Desktop integrity monitor">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={requireDesktopProbe}
            onChange={(e) => setRequireDesktopProbe(e.target.checked)}
          />
          Require the desktop probe (background-app/external-display monitor) before candidate can start
        </label>
        <p className="text-xs text-zinc-500 mt-1.5 leading-relaxed">
          Leave this <strong>off</strong> for normal candidates. When on, the candidate must install
          and run a small monitoring app on their own computer <em>before</em> they can start the
          interview — it watches for cheating tools (ChatGPT, remote-control apps, etc.) and extra
          monitors that the browser can&apos;t see. Most candidates can&apos;t run it (it needs
          developer tools / admin rights), so turning it on will <strong>block them on the start
          screen</strong>. Camera-based proctoring — gaze, second face, tab-switching — works either
          way, so only turn this on for a controlled in-house setup.
        </p>
      </Field>

      <Field label="Screening strictness">
        <select
          value={strictness}
          onChange={(e) => handleStrictnessChange(e.target.value as StrictnessKey)}
          className="input"
        >
          {Object.entries(STRICTNESS_PRESETS).map(([key, preset]) => (
            <option key={key} value={key}>
              {preset.label}
            </option>
          ))}
          <option value="custom">Custom</option>
        </select>

        {strictness === "custom" && (
          <div className="mt-3 space-y-4 rounded-md border border-blue-200 bg-blue-50 p-3">
            <SliderField
              label="Auto-approve candidates who are at least a…"
              value={approveThreshold}
              onChange={handleApproveThresholdChange}
            />
            <SliderField
              label="Auto-decline candidates who are below a…"
              value={declineThreshold}
              onChange={handleDeclineThresholdChange}
            />
          </div>
        )}
      </Field>

      {/* Only ever reached by problems with nowhere better to go — a request that failed
        * outright, or an API rule about the payload as a whole. Everything that belongs to
        * a field is now rendered under that field. */}
      {error && (
        <p className="text-sm font-medium text-red-600 whitespace-pre-line" role="alert">
          {error}
        </p>
      )}

      <div className="flex items-center gap-3">
        <button type="submit" disabled={submitting} className="btn-primary">
          {submitting ? "Saving…" : submitLabel}
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel} className="btn-outline">
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

const SKILLS_MESSAGE = "Enter at least one skill — spaces or commas on their own aren't a skill.";

/** Order the fields appear in, so "the first problem" means the topmost one on screen
 * rather than whichever key happened to come first out of an object. */
const FIELD_ORDER = [
  "title",
  "jd_text",
  "required_skills",
  "min_years_experience",
  "max_notice_period_days",
  "salary_band_min",
  "salary_band_max",
];

/**
 * Scrolls the first field with a problem into view and focuses it.
 *
 * This form is several screens tall, so marking a field in red is only half an answer —
 * the one that needs attention is routinely above or below the fold at the moment the
 * submit button is pressed, which is how the original "nothing happened" feeling arises.
 */
function focusFirstError(problems: Record<string, string>) {
  const present = FIELD_ORDER.filter((name) => problems[name]);
  const first = present[0] ?? Object.keys(problems)[0];
  if (!first || typeof document === "undefined") return;
  const el = document.querySelector<HTMLElement>(`[data-field="${first}"]`);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  // focus() after the scroll so the browser does not jump instantly and then animate.
  window.setTimeout(() => el.focus({ preventScroll: true }), 300);
}

function splitList(value: string): string[] {
  return value
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}

function Field({
  label,
  required,
  error,
  children,
}: {
  label: string;
  /** Shown in red directly beneath the field. Validation messages used to collect at the
   * bottom of the form, which on a form this long meant the explanation was off screen
   * from the box it was about — and arrived naming raw API columns ("jd_text") rather
   * than the label above the field. */
  error?: string | null;
  /** Marks a field the form will not submit without — only title and job description,
   * which are the two the API rejects when blank (schemas/job.py). Everything else
   * defaults to an explicit "(Optional)" rather than to no marker at all: an unmarked
   * field reads as "nobody said", which is the ambiguity this is here to remove. */
  required?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="block text-sm font-medium mb-1">
        {label}
        {required ? (
          <>
            {/* The asterisk is decorative: colour and a glyph carry no meaning to a
              * screen reader, so the word itself is announced instead. */}
            <span className="text-red-600 ml-0.5" aria-hidden="true">
              *
            </span>
            <span className="sr-only"> (required)</span>
          </>
        ) : (
          <span className="ml-1 text-xs font-normal text-zinc-500">(Optional)</span>
        )}
      </span>
      {children}
      {error ? (
        // role="alert" so it is announced when it appears, rather than being something
        // only a sighted user scrolling past the field would ever discover.
        <p className="text-sm font-medium text-red-600 mt-1" role="alert">
          {error}
        </p>
      ) : null}
    </label>
  );
}

function WeightField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <div>
      <div className="flex items-center justify-between text-xs font-medium mb-1">
        <span>{label}</span>
        <span className="text-blue-800">{value.toFixed(2)}</span>
      </div>
      <input
        type="range"
        min={0}
        max={1}
        step={0.05}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-blue-600"
      />
    </div>
  );
}

function SliderField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <div>
      <div className="flex items-center justify-between text-xs font-medium mb-1">
        <span>{label}</span>
        <span className="text-blue-800">
          {getScoreLabel(value)} ({value})
        </span>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-blue-600"
      />
    </div>
  );
}
