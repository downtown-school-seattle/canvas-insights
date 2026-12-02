# Trying the demo

The demo is Insights running against a pretend Canvas with invented students,
teachers, courses and grades. It never connects to a real Canvas, Google
Cloud or email, so you can click anything. Changes last until the demo
restarts.

There are three ways to see it.

## Look at the screenshot tour

The [tour](https://downtown-school-seattle.github.io/canvas-insights/) shows
the main pages, one screenshot each, grouped by who uses them. Nothing to
install or sign in to.

## Click around in GitHub Codespaces

[Open the demo in Codespaces](https://codespaces.new/downtown-school-seattle/canvas-insights?quickstart=1).
You need a GitHub account.

1. Choose **Create new codespace** (the default machine is fine).
2. Wait a couple of minutes while it installs. The demo starts by itself and
   opens in a new browser tab. If the tab doesn't open, go to the **Ports**
   tab at the bottom of the editor and open the address for **Insights demo**
   (port 8000).
3. Pick someone to be from the list: a teacher, a student, an advisor, a
   counselor or an administrator. To come back to the list, go to the demo's
   address with nothing after it.

If you closed the demo, start it again from the terminal:

```
python scripts/demo.py
```

**Cost.** A codespace runs in your own GitHub account and counts against
the free monthly hours GitHub gives every personal account; the demo uses a
small machine. Stop or delete the codespace when you're done, from
[github.com/codespaces](https://github.com/codespaces). It costs the
project nothing.

## Run it on your own computer

With Python 3.13 or later:

```
git clone https://github.com/downtown-school-seattle/canvas-insights.git
cd canvas-insights
pip install -r requirements.txt
python scripts/demo.py
```

Then open http://localhost:8000.

## What's different from a real install

- You're signed in by picking a person, not by opening Insights from Canvas.
- Messages, emails and calendar invites aren't sent; calendar invites are
  printed in the terminal instead.
- Everything is kept in memory, so restarting the demo starts over.

When you're ready to set Insights up for your school, see the
[setup guide](SETUP.md).

## For maintainers

The list of demo people and pages lives in `scripts/demo_tour.py`; the start
page and the tour both read it, and the tests check that every `/demo/...`
sign-in in `scripts/demo.py` is listed. The tour is built by
`scripts/make_tour.py` (Playwright screenshots of the demo) and published by
`.github/workflows/tour.yml` whenever the pages change on `main`. That
workflow only runs while the repository is public; turn it on once under
**Settings → Pages → Source: GitHub Actions**. The Codespaces setup is
`.devcontainer/devcontainer.json`.
