# Changelog

Each release lists what changed and any step needed after deploying
(**Upgrading**). Releases are tagged `vMAJOR.MINOR.PATCH`.

## v1.0.0 (2026-12-01)

First release shared with other schools. Course views, Student support,
Requests, Home, student profiles, work recovery, academic support plans,
the 4-year planner, college counseling, course evaluations, the curriculum
map, Settings, the nightly job (summary email, clean-up, BigQuery export),
usage counts and former-student clean-up.

**Upgrading** (from an earlier, unreleased copy):

- Canvas API scopes: if your API key enforces scopes, add
  `url:GET|/api/v1/courses/:course_id/modules` and
  `url:GET|/api/v1/courses/:course_id/modules/:module_id/items` (Start units
  from Canvas modules), and check the full list in docs/SETUP.md.
- Copy link: re-save the LTI developer key in Canvas (or re-enter its config
  URL) so Canvas sends the new `canvas_tool_id` custom field, or paste the
  Insights link under Settings → Insights admins → Links to pages.
- School profiles moved out of the shared code: if your school's choices were
  in `insights/profiles/<host>.toml`, move them to `SCHOOL_PROFILE` in
  `deploy/env.yaml` (see "Your school's profile" in docs/SETUP.md).
