# Changelog

Each release lists what changed and any step needed after deploying
(**Upgrading**). Releases are tagged `vMAJOR.MINOR.PATCH`.

## Unreleased

- Deploy automatically: `python3 scripts/setup.py autodeploy` makes a Cloud
  Build trigger that deploys each new release from GitHub (or each change to
  main), using `deploy/cloudbuild.yaml`. See SETUP.md, Deploying automatically.

- Course evaluations: a make-up period. Reviewers choose a last day; students
  who missed an evaluation in class answer it on their own (it's on their
  Home), and reviewers can message them, with no teacher reopening it.

- Course evaluations: a Canvas course with more than one section can be
  opened one section at a time. Results stay one set for the course.

- Curriculum map: the course guide shows each department's pathway step by
  step, with what each course comes after, instead of one straight line. It
  uses the 4-year planner's "Comes after" codes, or the number in each code.

- Curriculum map: curriculum leads review course pages. A page marked ready
  shows on leads' Home and at the top of Progress and documents; a lead marks
  it **Reviewed** or sends it back with a comment. Changing a reviewed page
  sends it back for review.
- Curriculum map: the self-study Download buttons work inside Canvas, and say
  what went wrong if a document can't be built.

- The setup script gives Cloud Build's account the Cloud Run Builder role
  before the first deploy, so new projects no longer fail with "the default
  service account is missing required IAM permissions".

## v1.0.0 (2026-12-01)

First release shared with other schools. Course views, Student support,
Requests, Home, student profiles, work recovery, academic support plans,
the 4-year planner, college counseling, course evaluations, the curriculum
map, Settings, the nightly job (summary email, clean-up, BigQuery export),
usage counts and former-student clean-up, and a setup check
(Settings → Insights admins) that checks Canvas, storage and the nightly job
and says how to fix what isn't right. `scripts/setup.py` (with an Open in
Cloud Shell button and guide) sets up a new copy or updates one.
To try it first: the demo, in GitHub Codespaces or on your own computer, and
a screenshot tour ([Trying the demo](docs/DEMO.md)).

**Upgrading** (from an earlier, unreleased copy):

- Canvas API scopes: if your API key enforces scopes, add
  `url:GET|/api/v1/courses/:course_id/modules` and
  `url:GET|/api/v1/courses/:course_id/modules/:module_id/items` (Start units
  from Canvas modules), and check the full list in docs/SETUP.md.
- Copy link: re-save the LTI developer key in Canvas (or re-enter its config
  URL) so Canvas sends the new `canvas_tool_id` custom field, or paste the
  Insights link under Settings → Insights admins → Links to pages.
- School choices belong in Insights: run the setup check and choose **Keep in
  Insights** to copy any choices kept only in `deploy/env.yaml`
  (`SCHOOL_PROFILE`, `SCHOOL_SETTINGS`) or a profile file into Insights'
  own settings. The school's name, time zone and school-year start are now
  on Settings → Insights admins. Profiles are no longer in the shared code.
