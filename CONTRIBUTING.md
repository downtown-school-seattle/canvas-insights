# Contributing

Issues and pull requests are welcome. Insights is shared as is: there's no
support commitment, and changes are reviewed when there's time.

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
- **Words:** write for the person doing the task, in the words they see on
  screen. Update `docs/SETUP.md`, the guides in `docs/guides`, and
  `CHANGELOG.md`.
- Try it with `python scripts/demo.py`. If you add a page or a demo sign-in, list it in `scripts/demo_tour.py` (the tests check) so it shows on the demo start page and, if marked for the tour, in the screenshot tour ([docs/DEMO.md](docs/DEMO.md)).
