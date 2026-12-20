# Contributing

Issues and pull requests are welcome. Insights is shared as is: there's no
support commitment, and changes are reviewed when there's time.

- **Say who made each change.** Open pull requests from your own GitHub
  account, and end your `CHANGELOG.md` entry with your name, like *(Tim)*,
  plus who suggested it if someone else did. If an AI assistant writes the
  code, the commits are still yours: commit as yourself, with a
  `Co-authored-by:` line for the assistant.
- **Significant changes get a second look.** A new part of Insights, a
  change to what's stored or who can see it, Canvas scopes, or deploying:
  ask another maintainer to review the pull request before merging.
- **Keep school choices out of code.** Anything one school would set
  differently belongs in settings (`school.example.toml`, the Settings page)
  or a school's `SCHOOL_PROFILE`, not in the code.
- **Read Canvas as the signed-in person**, and store as little as possible.
  Never store grades, submissions or Canvas comments.
- **Tests:** `python -m pytest` runs against a fake Canvas (`tests/fake_canvas.py`).
  Add a test with each change. A new Canvas API call needs its scope in
  `docs/SETUP.md` and `deploy/env.example.yaml` (a test checks).
- **Pages:** plain HTML, CSS and JavaScript, no build step, no outside
  scripts, no inline scripts or styles (the pages run under a strict content
  security policy). Check `node --check` on changed scripts.
- **Asked of you, first:** when a page shows a record that someone is asked
  to add to or decide on (a plan, a request, a review), put what *that
  person* is asked to do at the top with `Insights.asked()` (common.js), then
  `Insights.fullHeading()` and the full record below. Their own inputs and
  buttons live only in that panel; the full record is for reading. Lists do
  the same: the ones waiting on this person first, then everything.
- **Guides:** a page with a workflow of several steps registers a guide
  with `Insights.guides(page, [...])` (static/guides.js): each step can
  open a view, point at a button or field, and move on when it's done. Mark
  the main one `auto` so it starts the first time someone opens the page.
  Keep each step to a sentence or two, in the words on screen.
- **Words:** write for the person doing the task, in the words they see on
  screen. Update `docs/SETUP.md`, the guides in `docs/guides`, and
  `CHANGELOG.md`.
- Try it with `python scripts/demo.py`. If you add a page or a demo sign-in, list it in `scripts/demo_tour.py` (the tests check) so it shows on the demo start page and, if marked for the tour, in the screenshot tour ([docs/DEMO.md](docs/DEMO.md)).

## Quality checks

`python scripts/quality.py out/ node_modules/axe-core/axe.min.js` (after
`npm install --no-save axe-core@4` and `python -m playwright install chromium`)
opens every demo tour stop at 1280px and 390px and fails on serious or
critical accessibility problems, browser console errors, or a page wider than
the phone's screen. Screenshots and `report.json` land in `out/`. CI runs it on
every pull request and keeps the screenshots for two weeks.
