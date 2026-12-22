# TyHire User Manual

### For HR, Recruiters & Interviewers — no technical knowledge required

TyHire is an AI-assisted hiring platform. It helps you screen resumes, run phone
screens, and conduct proctored video interviews — and it brings every signal together
into one clear scorecard.

**One principle runs through the whole product: the AI assists, you decide.** Every
score, flag and suggestion is advisory. Nothing ever auto-rejects or auto-hires a
candidate. A human always makes the call.

<PAGEBREAK>

## Contents

1. Signing in and finding your way around
2. Your dashboard
3. Creating a job posting
4. Screening resumes
5. Reviewing a candidate
6. Phone screening (L1)
7. Campus bulk screening
8. Scheduling an interview
9. Conducting an interview (interviewer panel)
10. Reading the evaluation scorecard
11. The review queue
12. What the scores mean
13. Settings — HR users and email
14. Tips and frequently asked questions

<PAGEBREAK>

## 1. Signing in and finding your way around

Open TyHire in your browser (your administrator will give you the address — on a local
setup it is **http://localhost:3000**) and sign in with the email and password you were
given.

A few things to know:

- **There is no sign-up page.** HR accounts are created by an administrator, not
  self-registered. If you need an account, ask your admin to add you under **HR Users**.
- **If your organisation has it enabled**, you can also sign in with **Google** or
  **Microsoft** — but only for an email that already has a TyHire account.
- If you are ever logged out unexpectedly, just sign in again. Sessions last about a week.

![The HR sign-in screen. HR accounts are created by an administrator — there is no public sign-up.](figures/fig_login.png)

### The top navigation bar

| Menu item | What it is for |
|---|---|
| **Dashboard** | Your home screen — what needs your attention right now |
| **Jobs** | Your roles, and the screening board for each one |
| **Schedule Interview** | Create interview links without opening a candidate record |
| **Review Queue** | Completed interviews that need a human look |
| **HR Users** | Add or remove HR accounts (admins only) |

<PAGEBREAK>

## 2. Your dashboard

Logging in drops you on the **Dashboard** — a single view of everything happening across
all your jobs, so you are not hunting through each role to find what needs you.

![The recruiter dashboard: key numbers, the "needs your attention" queue, pipeline bars and recent activity.](figures/fig_dashboard.png)

It shows:

- **Key numbers** — active jobs, candidates by stage, interviews pending and completed.
- **Needs your attention** — the queue of things waiting on a human: candidates in
  Review, interviews awaiting a decision, resumes that failed to process, and duplicates.
- **Pipeline bars** — how your candidates are split across Approved / Review / Declined.
- **Interviews** — what is scheduled and what has finished.
- **Recent activity** — a running log of what you and your team have done.

Think of the dashboard as your to-do list. Everywhere it mentions a count, you can click
through to the list behind it.

<PAGEBREAK>

## 3. Creating a job posting

**Jobs → + New job.** The job is where you define what "a good candidate" means. Every
resume is scored against it, so it is worth getting right.

![Your Jobs list — each role can be cloned, archived or deleted, and opens its own screening board.](figures/fig_jobs_list.png)

### The fast way: paste a job description you already have

At the very top of the form is **"Have a JD already? Auto-fill the form."** Paste in an
existing job description and TyHire reads it and fills in the structured fields for you —
title, skills, minimum experience, level, work mode, locations, notice period and salary.

It only fills in what the description actually states, and it never blanks out something
you have already typed. This is the single biggest time-saver on the page.

![The top of the job form: paste an existing JD to auto-fill, then the title and the two skills lists (Required / must-have and Good-to-have).](figures/fig_job_form.png)

### Title and description

Enter the **title**. For the description you can either write it yourself or click
**Generate JD from details** — TyHire drafts a full job description from everything you
have entered (skills, experience, work mode, locations and so on), not just the title.
There is also an optional **"Key responsibilities & requirements"** notes box if you want
to steer the draft.

### Skills — two lists

| List | Effect |
|---|---|
| **Required / must-have skills** | The core skills every candidate is matched against. This is the load-bearing list — it drives scoring, interview questions and the phone screen. |
| **Good-to-have skills** *(optional)* | Nice extras. They count for less and can be left empty. |

Enter skills comma-separated, e.g. `Python, SQL, REST APIs`.

### Level and work mode

- **Level** — *Experienced* or *Fresher / entry-level*. Freshers are scored on education,
  projects and internships rather than work history, so an entry-level candidate is not
  punished for having no career behind them.
- **Work mode** — *On-site*, *Hybrid* or *Remote*. **Choosing Remote skips the location
  check entirely.**

### Eligibility rules (knockouts)

These are hard rules, not AI judgement. A candidate who fails any of them is marked **not
eligible** and goes straight to Declined, with the reason recorded.

- **Minimum years of experience** — measured from the dates on the candidate's listed
  roles, not the total they claim.
- **Allowed locations** — e.g. `Bangalore, Chennai`.
- **Maximum notice period**, in days.
- **Salary band** — anyone expecting *above the maximum* is knocked out.

**Leave a field blank to skip that check.** Blank is not "zero" — it means "don't test
this".

> **Live preview — "Who gets auto-declined."** As you fill these in, an amber card shows,
> in plain English, exactly which candidates your current rules will reject (for example
> "Has less than 2 years of experience", "Is based outside Bangalore, Chennai"). Check it
> before you post so no one is surprised by an auto-decline.

![The live eligibility preview spells out, in plain English, exactly who the current rules will auto-decline.](figures/fig_eligibility.png)

### Campus mode

Tick **Campus Recruitment / College Hiring Mode** for college drives. It adds four more
eligibility rules: minimum CGPA, maximum active backlogs, eligible passing batches, and
eligible degrees/branches.

### What the score should reward

**Fit-score priorities** has five options: Skills, Experience, Education, Certifications
and Communication. Emphasising one gives it more weight; a live preview shows where that
lands (e.g. *Skills 33% · Experience 17% · …*). For finer control, switch to **custom
weights** and set each with a slider.

### Screening strictness

This decides where the Approved / Review / Declined lines fall:

| Preset | Auto-approve at | Auto-decline below |
|---|---|---|
| **Strict** — only strong matches | 85 | 50 |
| **Balanced** *(recommended)* | 75 | 40 |
| **Lenient** — cast a wider net | 60 | 30 |
| **Custom** | your choice | your choice |

Anything between the two numbers lands in **Review**.

### Desktop monitor

**Require the desktop probe** means the candidate must run a small background-monitor
program before they can start their interview. Leave it **off** unless you run interviews
in a controlled, in-house setting — most candidates cannot run it, and it will block them
on the start screen. Camera-based proctoring works either way.

### Editing a job later

You can edit a job from its own page. Note the warning there: **changes only apply to
future scoring.** Candidates already uploaded keep the scores they got and are not
re-evaluated.

<PAGEBREAK>

## 4. Screening resumes

Open the job and use the upload bar at the top. **Drag and drop** one or more **PDF or
DOCX** files onto it (or click to browse), optionally tag where they came from in the
**Source** box (`referral`, `LinkedIn`…), and click **Upload resumes**.

Each resume goes through the same pipeline automatically:

1. **Text extraction** — if a PDF has no selectable text (a scan or photo), TyHire reads
   the image instead. These are marked *Parsed via OCR fallback*.
2. **Parsing** — name, contact details, education, work history, projects, skills,
   certifications, total experience, location, notice period, expected salary.
3. **Duplicate check** — against other candidates on the same job (email, phone, or a
   close name match).
4. **Eligibility rules** — your knockouts.
5. **Keyword-stuffing check** — looks for invisible or microscopic text used to game
   keyword matching. Being caught here is an automatic knockout.
6. **Scoring** — against everything you defined on the job.

Larger batches take a while — roughly 10–12 seconds per resume, because each one involves
reading the document and an AI call. A batch of ten is a couple of minutes.

### Reading the board

Three columns: **Approved**, **Review**, **Declined**. Each card shows the candidate's
name, their overall score out of 100, a blue **Tech** and purple **Comm** badge, how many
required skills matched and how many are missing, and how well their background fits.

![The screening board: Approved / Review / Declined columns, with the drag-and-drop upload bar and the campus-bulk button on top.](figures/fig_candidate_board.png)

Four things sit outside the columns:

- **Needs attention — failed to process** (amber). These resumes hit an error and were
  **never scored** — they are not "bad candidates". Fix the cause (usually a missing or
  invalid OpenAI key) and upload them again.
- **Duplicates** — someone already in the list for this job. Not scored, not bucketed.
- **Archived** — removed from the board with a reason, restorable.
- **🎓 Campus Bulk Drive Screening** — see section 7.

<PAGEBREAK>

## 5. Reviewing a candidate

Click any card to open the candidate's page.

- **AI Evaluation & Fit Breakdown** — the overall fit score with a plain-English label, a
  technical score, a communication score, and five category sub-scores each with the
  reasons behind them.
- **Skill Relevancy & Match Matrix** — their skills split into matched (green), missing
  and critical (amber), and irrelevant (grey).
- **Profession & Career Trajectory** — whether the role is a sensible next step:
  seniority match, industry/domain alignment, and a verdict of aligned / partial /
  misaligned.
- **Experience & Employment History** — how many years their listed roles actually add up
  to, next to the figure stated on the resume. If the resume claims materially more than
  the dates support, that is flagged — worth confirming, since a stated total often
  includes internships or study. Gaps of three months or more are listed. **A gap is a
  question to ask, not a mark against the candidate.**
- **Not eligible** — which knockout rules they failed, if any.

![A candidate's AI Evaluation & Fit Breakdown: overall fit, technical and communication scores, and the five category sub-scores each with the reasons behind them.](figures/fig_fit_breakdown.png)

### Things you can change

- **Screening details** — if you learn their notice period or expected salary during a
  call, enter it here. This re-runs the eligibility rules and can move them between
  buckets.
- **HR score adjustment** — nudge the score by up to ±20 (say, for a competing offer).
  **A reason is required** and is kept on the record. The headline score updates to show
  the adjusted number, with an `AI 55 · HR +10` sub-line.
- **HR decision** — move them to a different bucket outright. **A reason is required**, and
  your override always beats the AI's bucket.
- **Download fit report (PDF)** — the full assessment as a shareable file.
- **Remove candidate** archives them with a reason; **Delete permanently** removes them
  and their resume for good.

Every one of these is written to an audit trail with your name against it.

<PAGEBREAK>

## 6. Phone screening (L1)

If you do a phone screen before the formal interview, you can hand the recording to TyHire
and get a scored write-up back. Find **HR Phone Screening Call** on the candidate's page.

![The HR Phone Screening uploader accepts an audio file or a Teams/Zoom meeting video. The same page also shows the candidate's measured experience, eligibility, and your HR decision.](figures/fig_l1_uploader.png)

**You can upload either an audio file or a meeting video.** TyHire accepts:

- **Audio** — mp3, wav, m4a, webm, ogg, aac.
- **Meeting recordings** — **.mp4 / .mov / .mkv / .m4v**, such as a **Microsoft Teams or
  Zoom** recording you downloaded. TyHire automatically pulls the audio out of the video
  before analysing it, so you can upload the Teams file as-is.

What you get back — **three independent scores to help you decide**, each 0–100:

- **Communication** — verbal fluency, clear and concise articulation, listening, and
  professional confidence.
- **Behavior** — a combined read of *conduct and attitude* (professionalism, engagement,
  honesty and consistency) and *soft-skills and fit* (collaboration, adaptability, clarity of
  motivation for the move, and stability signals such as notice-period honesty).
- **Technical / Project Knowledge** — how well the candidate knows the **projects they
  actually worked on** and their own contribution: what they built, the decisions and
  trade-offs they made, and the tools they used. Specific, first-hand detail scores higher
  than vague or buzzword answers.

![What you get back: three independent scores — Communication, Behavior, and Technical / Project Knowledge — above the recommendation, vocal-tone read, and summary. Here the candidate scores high on communication and behavior but low on project depth, because the project they described didn't match the role.](figures/fig_l1_scores.png)

The three scores are deliberately **separate and can diverge** — someone can be a strong
communicator with shallow project depth, or the reverse — so you weigh each signal on its own.
They are **advisory**: TyHire never passes or rejects anyone.

Alongside the scores you also get:

- A **recommendation** — *Recommend L1 Technical*, *On Hold*, *Decline Candidate*, or *Needs
  Senior HR Review*.
- A **summary**, the **facts it picked out** of the call (notice period, salary, location,
  relocation, reason for the move), **strengths**, **red flags**, and **suggested next steps**
  for whoever runs the technical round.

The transcript is clickable — select any line to jump the audio player to that moment.
Note that who-said-what is **inferred by the AI from context**, so treat speaker labels as
a guide rather than a record. You can upload several calls; they appear as *Call #1*,
*Call #2* and so on.

**Comparing candidates.** When you select two or more candidates and open **Compare**, the
same three phone-screening scores appear side by side on the **L1 phone screen** row —
*Comm*, *Behavior* and *Tech/Project* — next to each candidate's recommendation. This lets
you weigh the three signals across people at a glance, alongside their skills, experience and
interview results.

![On the candidate comparison view, the L1 phone screen row shows each candidate's recommendation and the three scores — Communication, Behavior, and Technical / Project — as side-by-side chips, so you can compare the same signals across people.](figures/fig_l1_compare.png)

<PAGEBREAK>

## 7. Campus bulk screening

For college drives, **🎓 Campus Bulk Drive Screening** on the job page handles hundreds of
resumes at once. Two options:

- **Direct Resumes ZIP** — a `.zip` of PDFs/DOCXs. Everything is unpacked, checked against
  your job and campus rules, and scored.
- **College CSV Roster + ZIP** — the placement cell's spreadsheet plus the matching resume
  ZIP. Supported columns: Roll No, Name, Email, Phone, CGPA, Branch, Batch Year, Backlogs,
  Resume Filename. Files are matched to rows by filename, roll number or name.

Either way you get a live progress bar, a count of successes and issues, and a log of any
files that failed or could not be matched to a student. When it finishes, **View Results on
Board** drops you back on the buckets.

<PAGEBREAK>

## 8. Scheduling an interview

Once a candidate is **Approved**, a **Schedule interview** button appears on their page.
Click it and you get two links:

| Link | Give it to |
|---|---|
| **Candidate link** | The candidate |
| **Interviewer link** | Whoever is conducting the interview |

> **Treat both links as secrets.** Anyone holding a link can join that interview — there is
> no password on top. Send each to the right person and do not post them anywhere shared.

![After scheduling, TyHire shows a candidate link and a separate interviewer link. Neither person needs a TyHire account.](figures/fig_schedule_links.png)

Neither person needs a TyHire account. **Schedule Interview** in the top navigation does
the same thing but takes just a name, for a session that is not tied to a candidate record.

<PAGEBREAK>

## 9. Conducting an interview (interviewer panel)

### What the candidate does

When the candidate opens their link they are walked through a short setup: a consent step,
an **identity check** (a selfie, a quick liveness capture, a short voice sample and a photo
of a government ID), and a **screen-share** step. Then the video call starts. None of this
needs an account.

### The interviewer panel

Your link opens the **interviewer cockpit**. First comes a quick device check, then the
live panel opens, headed with the candidate's name.

![Opening the interviewer link shows the pre-join screen. A device check comes next — and the Join button still works if you choose to keep your camera off.](figures/fig_interviewer_prejoin.png)

On the call you get:

- **Live transcript** — the conversation transcribed as it happens.
- **Suggested questions** — AI-generated questions for the role, with a **Refresh** button
  for a fresh set. You can also type **your own question** and activate it, so your
  improvised questions get live scoring too.
- **Live answer performance bar** — a bar pinned at the top that shows a running 0–100
  score of how well the candidate is answering, rising and settling as they go. It is an
  at-a-glance read to help you steer the conversation — advisory, not a decision.
- **Live alerts** — if the proctoring signals pick something up (a second voice or face, a
  tab switch, the candidate looking off-screen, an external display), a banner pops over
  the call with a clear label so you can look and ask. These are prompts for you, never an
  automatic judgement.
- **Log your decision** — record your own read of the candidate and any notes.

![The AI-suggested question bank, tailored to the role. Pick a question to make it the "active" one, or type your own and activate it — either way, the next answer is scored against it.](figures/fig_interviewer_questions.png)

![A live answer in progress: the performance bar reads 95/100, the active question's key concepts tick green as the candidate covers them, and AI follow-up questions appear for you to ask next. Rate the answer on the spot — Strong Pass, Needs Follow-up, or Inaccurate.](figures/fig_interviewer_live.png)

When you end the call, TyHire transcribes and analyses the recording in the background
(about 30–60 seconds) and opens the **evaluation scorecard**.

<PAGEBREAK>

## 10. Reading the evaluation scorecard

The scorecard pulls every signal into one view. It opens automatically when you end a call,
and you can reopen it any time. Four headline tiles:

- **Interview Score** — how the candidate answered, scored by AI from the transcript. It
  separates **Knowledge** (did they know the answer?) from **Articulation** (did they
  explain it well?), shows a **confidence** level, and raises **flags** such as "knows it
  but explains badly" or "fluent but hollow". While analysis is still running it shows
  "⏳ Scoring…" and fills in on its own.
- **AI Fit (Resume)** — the résumé score from screening.
- **Cheating Risk** — a 0–100 read of the proctoring signals, where **0 means a clean
  session and 100 means many or serious red flags**. Higher is worse. It is advisory — a
  human decides what, if anything, it means.
- **Interviewer Read** — your own recorded decision.

![The consolidated scorecard that opens when you end a call: the four headline tiles — Interview Score, AI Fit, Cheating Risk (0 = clean), Interviewer Read — above a per-question breakdown that shows the AI's accuracy beside your own rating, your notes, and buttons to email or download the report as a PDF.](figures/fig_interviewer_scorecard.png)

Below the tiles you will find a per-question breakdown (the AI's accuracy next to your own
rating, shown separately so an honest disagreement does not look like a bug), strengths and
concerns, and the full transcript.

You can **download the scorecard as a PDF** or **email it** (see *Email settings* in
section 13). The PDF opens with a **Decision Summary** — the whole picture in one block,
plus a "Key points for review" list — followed by the detail.

> Every number on this scorecard is advisory. The platform never hires or rejects anyone.
> It gathers the evidence; you make the decision.

<PAGEBREAK>

## 11. The review queue

**Review Queue** in the top navigation lists completed interviews that need a human look —
typically because the proctoring signals flagged something, the interview score came back
with low confidence, or identity was not confirmed.

![The review queue lists completed interviews that need a human decision. Nothing here is auto-rejected.](figures/fig_review_queue.png)

Opening a session gives you the full picture: the recordings (candidate and interviewer),
the transcript, the proctoring flags with the moments they happened, the identity check,
and the scorecard. From here you confirm or clear each flag and record your decision.

![A completed interview review: the identity check, the interviewer's live read, the recordings, and the merged candidate + interviewer transcript.](figures/fig_review_detail.png)

![Flagged moments are timestamped and severity-ranked. You review each one and either Clear it or Confirm issue — the AI never decides for you.](figures/fig_flagged_moments.png)

<PAGEBREAK>

## 12. What the scores mean

A quick reference. All scores are advisory.

| Read-out | Scale | How to read it |
|---|---|---|
| **AI Fit (Resume)** | 0–100, higher is better | How well the résumé matches the job. Drives the Approved / Review / Declined buckets. |
| **Interview Score** | 0–100, higher is better | How the candidate answered, split into Knowledge and Articulation, with a confidence level and flags. |
| **Cheating Risk** | 0–100, **lower is better** | Proctoring signals. 0 = clean session, 100 = many/serious red flags. Advisory only. |
| **Interviewer Read** | your decision | Your own recorded judgement. |

Two reminders that matter:

- **A flag is a question, not a verdict.** An employment gap, an experience mismatch, or a
  proctoring signal is something to ask about — not a reason to reject on its own.
- **AI soft signals (voice tone, facial expression, proctoring) are review aids.** They are
  never used to automatically pass or fail anyone, by design.

For a fuller plain-English explainer you can share with your team, see the **Candidate
Scoring Guide** handout (`docs/candidate-scoring-guide.pdf`).

<PAGEBREAK>

## 13. Settings — HR users and email

### HR users (admins only)

**HR Users** in the top navigation. Admins can add a user (email, optional display name,
and a temporary password to hand over) and remove users. Non-admins can see the list but
not change it. Two rules are enforced: you cannot delete your own account, and you cannot
delete the last remaining admin.

![The HR Users screen — admins add a user with an email and a temporary password, or remove one.](figures/fig_hr_users.png)

### Email settings

**Email settings** (header → Email settings, HR sign-in required) is where you configure
the account that sends evaluation reports. You can set up two senders at once — a **Gmail /
SMTP** account and a **Microsoft 365 / Outlook** account — and choose which one is active.
Each has a **Test connection** button that sends a short test email so you can confirm it
works before relying on it.

![Email settings: configure a Gmail/SMTP sender and/or a Microsoft 365 sender, then pick which one is active.](figures/fig_email_settings.png)

<PAGEBREAK>

## 14. Tips and frequently asked questions

**Does TyHire ever reject a candidate automatically?**
No. The eligibility knockouts move a candidate to Declined based on hard rules you set
(experience, location, notice, salary), but every AI score and flag is advisory. A human
always makes the final call, and you can override any bucket.

**A resume shows under "failed to process" — is the candidate bad?**
No. It hit a technical error and was never scored. The usual cause is a missing or invalid
AI key. Once that is fixed, upload the resume again.

**Why did a candidate get auto-declined?**
They failed one of your eligibility knockouts. Open their page — the **Not eligible**
section lists exactly which rule. The job form's amber preview card shows these rules
before you post.

**The interview tab will not close by itself.**
That is a browser security rule, not a bug — a tab you opened from a pasted link cannot be
closed by the page. Just close it yourself; the evaluation is already saved.

**How long does screening take?**
Roughly 10–12 seconds per resume, because each one is read and scored by AI. A batch of ten
is a couple of minutes.

**Can I re-use an old interview link?**
Links are per-session and should be treated as secrets. Generate a new interview when you
need one, and only share each link with the intended person.

**Who can see my jobs and candidates?**
Every HR user in your organisation can see every job and candidate. There is no per-user
ownership. Keep that in mind when deciding who gets an HR account.

---

*TyHire is a product of Tychons Solution Pvt Ltd. This manual describes the HR-facing
features; your administrator handles installation and configuration.*
