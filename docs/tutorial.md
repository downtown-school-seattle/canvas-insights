# Set up Insights for Canvas

## Before you start

You'll set up your own copy of Insights in your school's Google Cloud
project. It takes about 30 minutes, most of it waiting.

You need:
- A Google Cloud project with **billing turned on** (Insights typically
  stays in or near the free tier for a small school).
- Your school's Canvas address, like `https://yourschool.instructure.com`.
- A Canvas admin for about 15 minutes, partway through.

Insights is shared as is, with no support. The full guide is
`docs/SETUP.md`.

## Run the setup script

Paste this into the terminal below and press Enter:

```bash
python3 scripts/setup.py
```

It asks for your project, region and Canvas address, then:
1. turns on the Google services Insights needs and creates its database,
2. creates its service accounts and secrets, and lets Cloud Build build it,
3. deploys Insights (a few minutes the first time),
4. shows your Canvas admin what to create (see the next step),
5. deploys and schedules the nightly job.

Every command is printed before it runs. If anything fails, fix what it
says and run the script again: it picks up where it left off.

## Make the Canvas keys

When the script reaches the Canvas step, it prints exactly what a Canvas
admin enters in **Admin → Developer Keys**: an LTI key (from a URL the
script gives) and an API key (with a list of scopes to tick). Then type in
the two client IDs and the API key's secret.

Not ready? Leave the first question blank, finish the rest, and later run:

```bash
python3 scripts/setup.py canvas
```

## Install it in Canvas

In a Canvas account or sub-account: **Settings → Apps → View App
Configurations → + App**, choose **By Client ID**, paste the LTI key's
client ID, then **Submit** and **Install**. For a pilot, install it in one
sub-account first.

## Check it and set your school's choices

Open **Insights** from Canvas's left-hand menu as a Canvas admin, then
**Settings → Getting started and admins → Run the setup check**. Each line says
whether it's working and how to fix it if not.

On the same Settings page, set your school's name and time zone, then work
through each area: accommodations and test times (Requests), flag thresholds
(Student support), departments (Scope & sequence), and which parts of Insights
you use.

## Later: updates

To update to the newest release:

```bash
python3 ~/cloudshell_open/canvas-insights/scripts/setup.py update
```

(The setup script prints this line at the end too, with the folder it's in.)

It shows what changed (including any step needed in Canvas), redeploys, and
reminds you to run the setup check.

Or have each release you publish on GitHub deploy by itself:

```bash
python3 ~/cloudshell_open/canvas-insights/scripts/setup.py autodeploy
```

## Optional extras

In `docs/SETUP.md`: calendar invites for test bookings, the daily summary
email, BigQuery dashboards, Firestore backups and error alerts.
