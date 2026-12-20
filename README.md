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
- Narrow any view to a grading period, a section, a differentiation tag,
  summative or formative work, or one assignment group.

**From Canvas's left-hand menu (everyone, by role):**
- **Home:** what's waiting for each person, most urgent first.
- **Requests:** students plan absences against the work actually due and
  book test accommodations; each teacher approves their own class.
- **Student support:** every student across every current course, with
  flags, and differentiation tags managed across the school.
- **Students:** one student at a glance across Insights, showing each person
  only what their role allows.
- **Work recovery:** a plan for catching up after a long absence, each
  teacher filling in their class's part from the Canvas work missed.
- **Academic support:** academic support plans, started by the people the
  school names, with input from teachers and the student.
- **4-year plan:** credits toward graduation from Canvas course history,
  next year's plan, advisor approval, summer and outside courses.
- **Scheduler:** next year's master schedule built from students' requests
  (4-year plans, or a file from the SIS for incoming students), with
  teachers, rooms, rules and study hall placed together, exported for the
  SIS to import. Every save is a version; drafts to try things in, a
  timeline, side-by-side comparison of setups and builds, and merging back.
- **Blackbaud (optional):** Canvas's courses, sections and class lists
  compared with Blackbaud's classes and changed only where someone ticks a
  change; optionally (off unless turned on) planned absences recorded in
  Blackbaud's attendance; advisories for
  the planner. Set up step by step in Insights (docs/BLACKBAUD.md).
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
  day-to-day choices without a redeploy. Every change is logged.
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
  Scope & sequence pages and each course's summative titles and dates; the
  settings people changed; and weekly usage counts, where each person is a
  code that changes every week. Grades, submissions and Canvas comments are
  never stored. docs/SETUP.md says what each part keeps.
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

Then, as a Canvas admin, open Insights and run **Settings → Insights admins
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
| `insights/home.py`, `profile.py`, `share.py` | Home, student profiles, links to pages |
| `insights/desk.py` | Requests: absences and test accommodations |
| `insights/recovery.py`, `eap.py` | Work recovery and academic support plans |
| `insights/planner.py` | 4-year planner |
| `insights/scheduler.py`, `schedule_solver.py` | Scheduler: setup, imports, exports, and the solver |
| `insights/schedule_versions.py` | Scheduler versions, drafts, comparing and merging |
| `insights/blackbaud.py`, `rosters.py`, `attendance.py` | Blackbaud (SKY API): connecting, Courses & rosters, attendance |
| `insights/counseling.py` | College counseling |
| `insights/evals.py` | Course evaluations |
| `insights/curriculum.py` | Scope & sequence |
| `insights/settings_store.py`, `settings_page.py`, `config.py` | Settings |
| `insights/notify.py`, `jobs.py` | Messages, the nightly job (summary email, clean-up, BigQuery export) |
| `insights/usage.py`, `cleanup.py` | Usage counts, former students |
| `insights/store.py` | Firestore (and an in-memory store for tests) |
| `insights/static/`, `templates/` | The pages |

## Development

```
pip install -r requirements.txt pytest
python -m pytest                # tests run against a fake Canvas
python scripts/demo.py          # then open http://localhost:8000
```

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
