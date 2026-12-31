# Insights for Canvas

A free, MIT-licensed LTI 1.3 tool for schools on Canvas. It puts the things
teachers, advisors, counselors and student support teams usually piece
together from Canvas, forms and spreadsheets in one place inside Canvas, and
each school runs its own copy.

Started at a small independent school in Seattle and shared as is (see
[Support](#support)).

**See it first:** the [screenshot tour](https://downtown-school-seattle.github.io/canvas-insights/),
or [click around the demo in GitHub Codespaces](https://codespaces.new/downtown-school-seattle/canvas-insights?quickstart=1)
(invented people and a pretend Canvas; runs on your own GitHub account's free
hours). More in [Trying the demo](docs/DEMO.md).

**Use it at your school:** [Adopting Insights](docs/ADOPTING.md) is the whole path, from a Google Cloud
project to the first week, with a public demo you can host for colleagues.

## What it does

**In each course (teachers):**
- **Students:** every grade, comment and rubric comment for each student,
  searchable, with a score trend and support flags (several missing
  assignments, a low grade or summative average, scores dropping, often late,
  nothing turned in lately).
- **Grading:** what's waiting to be graded and for how long, turnaround, how
  much graded work has a comment, and a small chart of how the class scored on
  each assignment.
- **Missing work** and **blind spots** (paper work nobody marks missing,
  graded work with no due date, unpublished work past due).
- **Gradebook check:** whether each Canvas gradebook is finished for a grading period.
- **Setup:** the school's checklist for getting the course ready, with the
  items Canvas can show ticked by themselves.
- **AI disclosures:** who has filled in the school's AI use disclosure for
  each assignment that asks for one, what they wrote, and a reminder to
  those who haven't.
- Narrow any view to a grading period, a section, a differentiation tag,
  summative or formative work, or one assignment group.

**On assignments (students and teachers):** the school's **AI use
disclosure** at the bottom of an assignment that asks for one; teachers turn
it on from the assignment's Edit page. A copy goes into SpeedGrader.

**From Canvas's left-hand menu (everyone, by role):**
- **Home:** what's waiting for each person, most urgent first, with cards to
  mark done or snooze, pinned pages and what's new; a **bell** keeps every
  notice Insights sent them. Pages refresh themselves while open.
- **Requests:** students plan absences against the work actually due and
  book test accommodations; each teacher approves their own class.
- **Student support:** every student across every current course, with
  flags, and differentiation tags managed across the school.
- **Students:** one student at a glance across Insights, showing each person
  only what their role allows, with **Term at a glance**: absences, missing
  work and grades by week, read from Canvas as the person looking.
- **Class attendance:** absences and tardies by class from Blackbaud, with
  lines for each term (or class) that flag students to advisors.
- **Arrivals & exits:** a checklist for each student who joins or leaves
  partway through the year, and for new staff (with a mentor).
- **Work recovery:** a plan for catching up after a long absence, each
  teacher filling in their class's part from the Canvas work missed.
- **Academic support:** academic support plans, started by the people the
  school names, with input from teachers and the student.
- **4-year plan:** credits toward graduation from Canvas course history,
  next year's plan, advisor approval, summer and outside courses.
- **Academic records:** the graduation audit, next year's course requests,
  and academic standing lists, for the registrar and the dean.
- **Test & project calendar:** the major work due each school day, and the
  days a student has too much of it, before they happen.
- **Course setup** (admins write the checklist teachers see in each course),
  **course rollover** (what next year's courses start with, each teacher
  choosing), the **course catalog** (the program of studies, shareable), and
  **Canvas tools** (earlier courses for teachers, and a Canvas check-up).
- **Scheduler:** next year's master schedule built from students' requests
  (4-year plans, or a file from the SIS for incoming students), with
  teachers, rooms, rules and study hall placed together, exported for the
  SIS to import. Every save is a version; drafts to try things in, a
  timeline, side-by-side comparison of setups and builds, and merging back.
- **Admin tools** (its own item in the left-hand menu, for Canvas account
  admins, opening only for Insights' admins): Account changes, new students
  from Ravenna and data retention, each with where it stands.
- **Blackbaud (optional):** Canvas's courses, sections and class lists
  compared with Blackbaud's classes and changed only where someone ticks a
  change; optionally (off unless turned on) planned absences recorded in
  Blackbaud's attendance; advisories for
  the planner. Set up step by step in Insights (docs/BLACKBAUD.md). Schools on Veracross
  can read classes and rosters from it instead (docs/VERACROSS.md, early).
- **College counseling:** questionnaires, college lists, letter requests and
  counselor notes; each part can be switched off for schools that use
  another platform.
- **Course evaluations:** students answer in Insights; teachers see results
  once a reviewer shares them; reviewers see the whole faculty.
- **Scope & sequence:** each course's unit plan, vertical alignment,
  shared skills and themes lists, and the documents an accreditation
  self-study asks for. Summatives, earlier years of a course and its modules
  come from Canvas.
- **Settings:** admins, and the people they name for each area, change
  day-to-day choices without a redeploy; changes save as they're made and
  are logged. Everyone also has **Your settings** (colours including dark,
  text size, where Insights opens).
- A daily **summary email** for staff, Canvas messages when someone's asked
  to do something, a **usage** page (counts only, no names), and tools to
  clear out former students' records.

Nothing in Insights is written or suggested by AI.

## How it handles student data

- **It reads Canvas as the signed-in person.** Every request uses their own
  Canvas token, so it only sees what they can already see in Canvas.
- **Course analytics are never written down.** A course read from Canvas is
  kept in memory for a couple of minutes for that person, then discarded.
  Each person's Canvas token is kept only in their own encrypted session
  cookie.
- **What it stores, it stores in the school's own Google Cloud project**
  (Firestore, and optionally BigQuery): requests and teachers' decisions;
  work recovery, academic support and 4-year plans; college counseling
  questionnaires, lists, letters and notes; course evaluation responses;
  Scope & sequence pages and each course's summative titles and dates;
  class attendance counts from Blackbaud; arrivals, exits and new staff
  checklists; schedule change requests; course setup ticks; students' AI use
  disclosures; a copy of each notice Insights sent; each person's own
  settings; the settings people changed; and weekly usage counts, where each
  person is a code that changes every week. Grades, submissions and Canvas
  comments are never stored. [How Insights works](docs/FEATURES.md) says what
  each part keeps.
- **Blackbaud, if connected, is read with an account made for Insights**, and
  nothing changes there unless an admin turns on recording planned absences;
  then each record is sent by the person recording it, with their own
  Blackbaud sign-in (docs/BLACKBAUD.md).
- **Each person sees only their part.** Students see only their own
  requests, plans and questionnaires; teachers see what involves their own
  classes; the people a school names for each area see that area.
- **Each school hosts its own copy.** No one else, including the authors,
  ever holds another school's data. Former students' records can be
  downloaded and deleted from Settings.

## Setting it up

[![Open in Cloud Shell](https://gstatic.com/cloudssh/images/open-btn.svg)](https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https%3A%2F%2Fgithub.com%2Fdowntown-school-seattle%2Fcanvas-insights&cloudshell_git_branch=main&cloudshell_workspace=.&cloudshell_tutorial=docs%2Ftutorial.md&show=terminal)

The button opens Google Cloud Shell in your browser with a step-by-step
guide. One script (`scripts/setup.py`) turns on what Insights needs in your
school's Google Cloud project, deploys it, and tells a Canvas admin exactly
what to create: about 30 minutes, with nothing to install on your computer.
Insights runs on Google Cloud Run with Firestore; calendar invites, the
summary email and BigQuery dashboards are optional extras.

Then, as a Canvas admin, open Insights and run **Settings → Getting started and admins
→ Setup check**: it tests Canvas, storage and the nightly job, and says how
to fix anything that isn't right. Your school's choices (thresholds,
accommodations, test times, graduation requirements, which parts you use)
are set on the same Settings page, not in code.

**Documentation** ([docs/README.md](docs/README.md) says what to read for what):

- [docs/SETUP.md](docs/SETUP.md): setting up, by script or by hand; the
  nightly job, optional extras, updating and troubleshooting.
- [docs/FEATURES.md](docs/FEATURES.md): how each part works, who sees what,
  what it stores, and its choices.
- [docs/guides](docs/guides/README.md): short how-to guides for students and
  staff.

## Updating

In Cloud Shell, from the folder you set up from (the setup script prints
it): `python3 scripts/setup.py update`.
It shows what changed since your version (some releases need a step in
Canvas, such as a new API scope; see [CHANGELOG.md](CHANGELOG.md)), then
redeploys.
To have each new release deploy by itself instead, run
`python3 scripts/setup.py autodeploy` once ([Deploying automatically](docs/SETUP.md#deploying-automatically)).

## How it works

```
Canvas ──LTI 1.3 launch──▶ Insights (Flask on Cloud Run) ──▶ browser
   ▲                              │
   └──── Canvas API, as the  ─────┘
         signed-in person
```

A launch from Canvas is verified against Canvas's published keys; the first
time, Canvas asks the person to let Insights read Canvas as them (OAuth2).
Pages are plain HTML and JavaScript with no build step and no outside
scripts.

Code map:

| File | What it does |
| --- | --- |
| `insights/lti.py`, `oauth.py` | LTI 1.3 launch, Canvas sign-in, the Canvas configuration JSON |
| `insights/canvas.py`, `sources.py` | Canvas API client (paging, throttling) and reading a course |
| `insights/analytics.py`, `api.py`, `web.py` | Course views, flags and tags |
| `insights/support.py`, `school.py`, `tags.py` | Student support across the school |
| `insights/home.py`, `profile.py`, `term_strip.py`, `share.py` | Home, student profiles and their term at a glance, links to pages |
| `insights/inbox.py`, `prefs.py` | Notifications and "new since your last visit", Your settings |
| `insights/desk.py`, `accommodation_tags.py`, `changes.py`, `watch.py` | Requests: absences and test accommodations (from differentiation tags), schedule changes, and Canvas changes after a plan is set |
| `insights/recovery.py`, `eap.py` | Work recovery and academic support plans |
| `insights/planner.py` | 4-year planner |
| `insights/records.py`, `transitions.py`, `class_attendance.py` | Academic records, arrivals and exits (and new staff), class attendance |
| `insights/course_setup.py`, `rollover.py`, `catalog.py`, `workload.py` | Course setup, course rollover, the course catalog, the test & project calendar |
| `insights/canvas_tools.py`, `readiness.py`, `term_end.py` | Canvas tools, report card readiness, end of term |
| `insights/disclosures.py` | AI use disclosures on assignments |
| `insights/scheduler.py`, `schedule_solver.py`, `schedule_sample.py` | Scheduler: setup, imports, exports, the solver, and a made-up school to try it on |
| `insights/schedule_versions.py` | Scheduler versions, drafts, comparing and merging |
| `insights/blackbaud.py`, `rosters.py`, `attendance.py` | Blackbaud (SKY API): connecting, Courses & rosters, attendance |
| `insights/counseling.py` | College counseling |
| `insights/evals.py` | Course evaluations |
| `insights/curriculum.py`, `curriculum_docs.py` | Scope & sequence, and documents linked from Canvas |
| `insights/settings_store.py`, `settings_page.py`, `config.py` | Settings |
| `insights/branding.py`, `getting_started.py`, `setup_check.py` | The school's look, Getting started, the setup check |
| `insights/notify.py`, `mail.py`, `jobs.py` | Messages and emails, the nightly job (summary email, reminders, clean-up, BigQuery export) |
| `insights/google.py`, `security.py` | Google Cloud, Calendar and Drive over HTTPS; small crypto helpers |
| `insights/usage.py`, `cleanup.py` | Usage counts, former students |
| `docket/` | Docket, team tasks for faculty and staff: its rules, API, data, screens and tests, kept apart ([docs/DOCKET.md](docs/DOCKET.md)) |
| `insights/store.py`, `speed.py` | Firestore (and an in-memory store for tests); caching and compression |
| `insights/static/`, `templates/` | The pages (the classic look) |
| `frontend/`, `insights/spa.py` | The new look: React pages, built into `insights/static/app/`; `spa.py` decides who sees them and gives each page what it needs |
| `insights/schedule_adjust.py` | Adjusting a Scheduler build by hand: checking moves, working the results out again |

## Development

```
pip install -r requirements.txt && pip install pytest
python -m pytest                # tests run against a fake Canvas
(cd frontend && npm ci && npm run build)   # the new look (Node 22)
python scripts/demo.py          # then open http://localhost:8000
```

While working on the new look, `npm run dev` in `frontend/` rebuilds it as
files change (reload the page to see them), and `npm test` runs its tests.
Without a build, every page shows in the classic look.

The demo signs you in as invented people with invented courses, so you can
try every page without Canvas; its start page lists who you can be. See
[Trying the demo](docs/DEMO.md), which also covers the Codespaces setup and
the screenshot tour.

## Support

Insights is shared as is, free, with no support, warranty or service
commitment. The school that built it is happy to compare notes with other
schools, but doesn't consult on setting it up or running it. Issues and pull
requests are welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)); report
security problems privately (see [SECURITY.md](SECURITY.md)).

## License

MIT. See [LICENSE](LICENSE).
