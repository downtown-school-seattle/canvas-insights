"""Set up, or update, Insights in a Google Cloud project. Made for Cloud Shell.

    python3 scripts/setup.py            set up (safe to run again: it skips what's done)
    python3 scripts/setup.py canvas     enter or change the Canvas keys
    python3 scripts/setup.py update     update to the newest release (or: update v1.2.0)
    python3 scripts/setup.py autodeploy deploy each new release from GitHub by itself
    python3 scripts/setup.py notices    add the job that emails teachers right away
    python3 scripts/setup.py blackbaud  enter or change Blackbaud's SKY API keys (optional)
    python3 scripts/setup.py docket     make the database for Docket, team tasks for staff (optional)
    python3 scripts/setup.py calendars  add the job that keeps everyone's classes in Google Calendar (optional)
    python3 scripts/setup.py signin     add the job for the daily sign-in summary and alerts (optional)
    python3 scripts/setup.py tasks      add the job that runs long work like schedule builds on the server

It runs gcloud for you, so the only things to have ready are a Google Cloud
project with billing turned on, your Canvas address, and a Canvas admin for
about 15 minutes (the script tells you what they need). Every command it
runs is printed first. Only the standard library is used, so nothing needs
installing.

What it does, in order:
 1. Turns on the Google services Insights needs, and creates the Firestore
    database (Native mode) if there isn't one.
 2. Creates two service accounts: one for the app, one for the nightly job.
 3. Creates the app's secrets in Secret Manager (generated for you).
 4. Writes deploy/env.yaml and deploys the app, so it has its address.
 5. Walks a Canvas admin through the two developer keys, then saves their
    client IDs and the API key's secret.
 6. Deploys the nightly job and schedules it for weekday mornings, and the
    notices job the app starts to email teachers right away.
 7. Tells you what's left: installing in Canvas and running the setup check.

The optional extras (calendar invites, the summary email, BigQuery
dashboards, backups) are in docs/SETUP.md.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "deploy" / "env.yaml"
EXAMPLE = ROOT / "deploy" / "env.example.yaml"
APP_SA, JOB_SA = "canvas-insights", "insights-nightly"
SECRETS = {"SESSION_SECRET": "insights-session-secret", "TOOL_PRIVATE_KEY": "insights-tool-key",
           "API_CLIENT_SECRET": "insights-api-secret"}
PENDING = "pending-canvas-setup"  # stands in for the Canvas IDs until a Canvas admin makes the keys
APIS = ["run.googleapis.com", "cloudbuild.googleapis.com", "artifactregistry.googleapis.com",
        "secretmanager.googleapis.com", "firestore.googleapis.com", "cloudscheduler.googleapis.com",
        "iam.googleapis.com"]

DRY = False
ASSUME_YES = False


# --- Talking to the person and to gcloud ------------------------------------------


def say(text: str = "") -> None:
    print(text, flush=True)


def step(text: str) -> None:
    say(f"\n== {text}")


def ask(question: str, default: str = "", secret: bool = False, env: str = "") -> str:
    """A question, answered from INSIGHTS_<env> when set (for scripted runs)."""
    if env and os.environ.get(f"INSIGHTS_{env}"):
        return os.environ[f"INSIGHTS_{env}"].strip()
    if ASSUME_YES:
        return default
    prompt = f"{question}" + (f" [{default}]" if default and not secret else "") + ": "
    answer = (getpass.getpass(prompt) if secret else input(prompt)).strip()
    return answer or default


def yes(question: str, default: bool = True, env: str = "") -> bool:
    answer = ask(question + (" (Y/n)" if default else " (y/N)"), "y" if default else "n", env=env).lower()
    return answer.startswith("y")


def run(args: list[str], check: bool = True, capture: bool = False, data: str | None = None) -> subprocess.CompletedProcess:
    shown = " ".join(shlex.quote(a) for a in args)
    say(f"  $ {shown}")
    if DRY:
        return subprocess.CompletedProcess(args, 0, "", "")
    result = subprocess.run(args, text=True, input=data, capture_output=capture)
    if check and result.returncode != 0:
        if capture:
            sys.stderr.write(result.stderr or "")
        sys.exit(f"\nThat command failed. Fix what it says above, then run this script again: "
                 f"it picks up where it left off.")
    return result


def quiet(args: list[str]) -> subprocess.CompletedProcess:
    """A gcloud question whose answer decides what to do next (not printed)."""
    if DRY:
        return subprocess.CompletedProcess(args, 1, "", "")
    return subprocess.run(args, text=True, capture_output=True)


def gcloud(*args: str, project: str, check: bool = True, capture: bool = False, data: str | None = None):
    return run(["gcloud", *args, "--project", project, "--quiet"], check=check, capture=capture, data=data)


# --- deploy/env.yaml ---------------------------------------------------------------


def read_env() -> dict[str, str]:
    """Top-level single-line values of deploy/env.yaml (blocks like
    SCHOOL_SETTINGS are left as they are)."""
    out = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            m = re.match(r'^([A-Z][A-Z0-9_]*):\s*"?([^"|>]*?)"?\s*$', line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def write_env(values: dict[str, str]) -> None:
    """Set top-level values in deploy/env.yaml, keeping everything else."""
    lines = ENV.read_text().splitlines() if ENV.exists() else [
        "# Insights' deployment settings, written by scripts/setup.py. Kept out of git.",
        "# School choices (accommodations, thresholds...) are set on Insights' Settings page."]
    for key, value in values.items():
        new = f'{key}: "{value}"'
        for i, line in enumerate(lines):
            if re.match(rf"^{key}:", line):
                if not re.match(rf"^{key}:\s*[|>]", line):
                    lines[i] = new
                break
        else:
            lines.append(new)
    say(f"  (wrote {ENV.relative_to(ROOT)})")
    if not DRY:
        ENV.parent.mkdir(exist_ok=True)
        ENV.write_text("\n".join(lines) + "\n")


def set_scopes(enforced: bool) -> None:
    """Copy (or remove) the API_SCOPES block from env.example.yaml."""
    text = ENV.read_text() if ENV.exists() else ""
    text = re.sub(r"(?ms)^API_SCOPES:.*?(?=^\S|\Z)", "", text)
    if enforced:
        block = re.search(r"(?ms)^API_SCOPES:.*?(?=^\S|\Z)", EXAMPLE.read_text()).group(0)
        text = text.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n"
    if not DRY:
        ENV.write_text(text)


def scopes() -> list[str]:
    return re.findall(r"url:\S+", re.search(r"(?ms)^API_SCOPES:.*?(?=^\S|\Z)", EXAMPLE.read_text()).group(0))


# --- The steps ---------------------------------------------------------------------


def choose_project() -> tuple[str, str, str]:
    step("Your Google Cloud project")
    current = quiet(["gcloud", "config", "get-value", "project"]).stdout.strip()
    project = ask("Google Cloud project ID", current, env="PROJECT")
    if not project:
        sys.exit("Choose a project: create one at console.cloud.google.com, with billing turned on.")
    env = read_env()
    region = ask("Region (where Insights runs; pick one near you)", env.get("SETUP_REGION", "us-west1"), env="REGION")
    number = quiet(["gcloud", "projects", "describe", project, "--format=value(projectNumber)"]).stdout.strip()
    if not number and not DRY:
        sys.exit(f"Couldn't read project {project}. Check the ID, and that you're signed in (gcloud auth login).")
    run(["gcloud", "config", "set", "project", project], check=False)
    return project, region, number or "PROJECT_NUMBER"


def enable_services(project: str) -> None:
    step("1. Google services and storage")
    gcloud("services", "enable", *APIS, project=project)


def firestore(project: str, region: str) -> str:
    """Returns the database to use ("" for the default)."""
    found = quiet(["gcloud", "firestore", "databases", "list", "--project", project, "--format=value(name,type)"]).stdout
    dbs = {line.split()[0].rsplit("/", 1)[-1]: (line.split() + [""])[1] for line in found.splitlines() if line.strip()}
    if dbs.get("(default)") == "FIRESTORE_NATIVE":
        say("  Firestore (default database) is ready.")
        return ""
    if "(default)" in dbs:  # Datastore mode, used by something else: leave it alone
        if "insights" not in dbs:
            gcloud("firestore", "databases", "create", "--database=insights", f"--location={region}",
                   "--type=firestore-native", project=project)
        return "insights"
    gcloud("firestore", "databases", "create", f"--location={region}", "--type=firestore-native", project=project)
    return ""


def service_accounts(project: str) -> tuple[str, str]:
    step("2. Service accounts")
    out = []
    for name, title in ((APP_SA, "Insights for Canvas"), (JOB_SA, "Insights nightly job")):
        email = f"{name}@{project}.iam.gserviceaccount.com"
        if quiet(["gcloud", "iam", "service-accounts", "describe", email, "--project", project]).returncode != 0:
            gcloud("iam", "service-accounts", "create", name, f"--display-name={title}", project=project)
        gcloud("projects", "add-iam-policy-binding", project, f"--member=serviceAccount:{email}",
               "--role=roles/datastore.user", "--condition=None", "--format=none", project=project)
        out.append(email)
    app, job = out
    gcloud("iam", "service-accounts", "add-iam-policy-binding", job, f"--member=serviceAccount:{job}",
           "--role=roles/iam.serviceAccountTokenCreator", "--format=none", project=project)
    return app, job


def build_access(project: str, number: str) -> None:
    """Let Cloud Build build Insights from source.

    Newer projects build with the Compute Engine default service account, which
    often starts with no roles, so the first deploy fails with "the default
    service account is missing required IAM permissions". Give the project's
    build account the Cloud Run Builder role once, then wait for it to apply.
    """
    found = quiet(["gcloud", "builds", "get-default-service-account", "--project", project,
                   "--format=value(serviceAccountEmail)"]).stdout.strip()
    email = found.rsplit("/", 1)[-1] or f"{number}-compute@developer.gserviceaccount.com"
    has = quiet(["gcloud", "projects", "get-iam-policy", project, "--flatten=bindings[].members",
                 f"--filter=bindings.role=roles/run.builder AND bindings.members=serviceAccount:{email}",
                 "--format=value(bindings.role)"]).stdout.strip()
    if has:
        say(f"  The build account ({email}) can build Insights.")
        return
    gcloud("projects", "add-iam-policy-binding", project, f"--member=serviceAccount:{email}",
           "--role=roles/run.builder", "--condition=None", "--format=none", project=project)
    wait = int(os.environ.get("INSIGHTS_PERMISSION_WAIT", "60"))
    if wait and not DRY:
        say(f"  Gave the build account ({email}) the Cloud Run Builder role.")
        say(f"  Waiting {wait} seconds for Google to apply it...")
        time.sleep(wait)


def private_key() -> str:
    if DRY:
        return "-----BEGIN PRIVATE KEY-----\n(generated)\n-----END PRIVATE KEY-----\n"
    result = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
                            text=True, capture_output=True, check=True)
    return result.stdout


def secret_exists(project: str, name: str) -> bool:
    return quiet(["gcloud", "secrets", "describe", name, "--project", project]).returncode == 0


def put_secret(project: str, name: str, value: str) -> None:
    if secret_exists(project, name):
        gcloud("secrets", "versions", "add", name, "--data-file=-", project=project, data=value)
    else:
        gcloud("secrets", "create", name, "--data-file=-", project=project, data=value)


def make_secrets(project: str, app_sa: str) -> None:
    step("3. Secrets")
    for env, name in SECRETS.items():
        if secret_exists(project, name):
            say(f"  {name} already exists.")
        elif env == "SESSION_SECRET":
            put_secret(project, name, secrets.token_urlsafe(48))
        elif env == "TOOL_PRIVATE_KEY":
            put_secret(project, name, private_key())
        else:  # the Canvas API key's secret, entered once the key exists
            put_secret(project, name, PENDING)
        gcloud("secrets", "add-iam-policy-binding", name, f"--member=serviceAccount:{app_sa}",
               "--role=roles/secretmanager.secretAccessor", "--format=none", project=project)


# Optional: Blackbaud's SKY API (docs/BLACKBAUD.md). Only passed to the app
# once they exist, so a deploy never drops them.
BLACKBAUD_SECRETS = {"BLACKBAUD_CLIENT_SECRET": "insights-blackbaud-secret",
                     "BLACKBAUD_SUBSCRIPTION_KEY": "insights-blackbaud-key"}
# Optional: the Google client Docket connects people's calendars with (docs/DOCKET.md).
DOCKET_SECRETS = {"DOCKET_GOOGLE_CLIENT_SECRET": "insights-docket-google-secret"}


def deploy_app(project: str, region: str, app_sa: str) -> None:
    wanted = dict(SECRETS)
    wanted.update({k: v for k, v in {**BLACKBAUD_SECRETS, **DOCKET_SECRETS}.items() if secret_exists(project, v)})
    gcloud("run", "deploy", "canvas-insights", "--source", str(ROOT), "--region", region,
           "--allow-unauthenticated", "--service-account", app_sa, "--env-vars-file", str(ENV),
           # The same person keeps reaching the same instance, where their last read of Canvas is kept in memory.
           "--session-affinity",
           "--set-secrets", ",".join(f"{k}={v}:latest" for k, v in wanted.items()), project=project)


def deploy_job(project: str, region: str, job_sa: str, timezone: str, app_sa: str) -> None:
    step("6. The nightly job")
    gcloud("run", "jobs", "deploy", "insights-nightly", "--source", str(ROOT), "--region", region,
           "--service-account", job_sa, "--env-vars-file", str(ENV), "--command", "python",
           "--args=-m,insights.jobs", "--max-retries", "1", "--task-timeout", "15m", project=project)
    gcloud("run", "jobs", "add-iam-policy-binding", "insights-nightly", "--region", region,
           f"--member=serviceAccount:{job_sa}", "--role=roles/run.invoker", "--format=none", project=project)
    uri = f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/jobs/insights-nightly:run"
    exists = quiet(["gcloud", "scheduler", "jobs", "describe", "insights-nightly", "--location", region,
                    "--project", project]).returncode == 0
    gcloud("scheduler", "jobs", "update" if exists else "create", "http", "insights-nightly", "--location", region,
           "--schedule", "40 6 * * 1-5", "--time-zone", timezone, "--http-method", "POST", "--uri", uri,
           "--oauth-service-account-email", job_sa, project=project)
    deploy_notices(project, region, job_sa, app_sa)


def deploy_notices(project: str, region: str, job_sa: str, app_sa: str) -> None:
    """The small job the app starts to send its waiting emails (see
    insights/mail.py): same image and account as the nightly job, and the
    app may start it but nothing else."""
    say("  The notices job (emails teachers right away):")
    image = quiet(["gcloud", "run", "jobs", "describe", "insights-nightly", "--region", region, "--project", project,
                   "--format=value(spec.template.spec.template.spec.containers[0].image)"]).stdout.strip()
    source = ["--image", image] if image else ["--source", str(ROOT)]
    gcloud("run", "jobs", "deploy", "insights-notices", *source, "--region", region,
           "--service-account", job_sa, "--env-vars-file", str(ENV), "--command", "python",
           "--args=-m,insights.jobs,notices", "--max-retries", "1", "--task-timeout", "5m", project=project)
    gcloud("run", "jobs", "add-iam-policy-binding", "insights-notices", "--region", region,
           f"--member=serviceAccount:{app_sa}", "--role=roles/run.invoker", "--format=none", project=project)


def accounts(project: str, region: str) -> tuple[str, str]:
    """The service accounts this copy already runs as (it may have been set
    up by hand, with other names)."""
    app_sa = quiet(["gcloud", "run", "services", "describe", "canvas-insights", "--region", region, "--project", project,
                    "--format=value(spec.template.spec.serviceAccountName)"]).stdout.strip()
    job_sa = quiet(["gcloud", "run", "jobs", "describe", "insights-nightly", "--region", region, "--project", project,
                    "--format=value(spec.template.spec.template.spec.serviceAccountName)"]).stdout.strip()
    return (app_sa or f"{APP_SA}@{project}.iam.gserviceaccount.com", job_sa or f"{JOB_SA}@{project}.iam.gserviceaccount.com")


def notices() -> None:
    project, region, _ = choose_project()
    app_sa, job_sa = accounts(project, region)
    deploy_notices(project, region, job_sa, app_sa)
    say("\nDone. Teachers who have opened Insights now get an email when something needs them, from "
        "REMINDER_SENDER (or the calendar organizer), using the summary email's Gmail delegation.")


CALENDARS_JOB = "insights-calendars"


def _app_secrets(project: str, region: str) -> list[str]:
    """The web app's secrets, as --set-secrets wants them, for a job that runs with the app's settings."""
    raw = quiet(["gcloud", "run", "services", "describe", "canvas-insights", "--region", region, "--project", project,
                 "--format=json"]).stdout or "{}"
    try:
        env = json.loads(raw)["spec"]["template"]["spec"]["containers"][0].get("env") or []
    except (KeyError, IndexError, ValueError):
        env = []
    out = []
    for e in env:
        ref = (e.get("valueFrom") or {}).get("secretKeyRef") or {}
        if ref.get("name"):
            out.append(f"{e['name']}={ref['name']}:{ref.get('key') or 'latest'}")
    return out


def calendars() -> None:
    """The class calendars job (insights/class_calendars.py): everyone's classes from Blackbaud into their Google
    Calendar, every night (or every Monday) at 2:15am. Runs as the web app (it reads Blackbaud,
    and acts as people through the app's calendar.events delegation)."""
    project, region, _ = choose_project()
    env = read_env()
    tz = env.get("SETUP_TIMEZONE", "America/Los_Angeles")
    app_sa, job_sa = accounts(project, region)
    step("The class calendars job")
    gcloud("services", "enable", "calendar-json.googleapis.com", project=project)
    image = quiet(["gcloud", "run", "services", "describe", "canvas-insights", "--region", region, "--project", project,
                   "--format=value(spec.template.spec.containers[0].image)"]).stdout.strip()
    source = ["--image", image] if image else ["--source", str(ROOT)]
    secrets = _app_secrets(project, region)
    say("  The work is split across tasks, each changing calendars many at a time. One task is plenty for a few")
    say("  hundred people; add more for thousands (the first reads Blackbaud once and shares it).")
    tasks = ask("Tasks", env.get("CALENDARS_TASKS", "1"), env="CALENDARS_TASKS")
    tasks = str(max(1, min(20, int(tasks or 1)))) if str(tasks or "1").isdigit() else "1"
    write_env({"CALENDARS_TASKS": tasks})
    say("  How often: nightly puts a change made in Blackbaud today in calendars by morning; weekly runs Monday at")
    say("  2:15am. Admins can always start a run from Admin → Class calendars.")
    often = str(ask("Nightly or weekly", env.get("CALENDARS_SCHEDULE", "nightly"), env="CALENDARS_SCHEDULE") or "nightly").strip().lower()
    often = "weekly" if often.startswith("w") else "nightly"
    write_env({"CALENDARS_SCHEDULE": often})
    gcloud("run", "jobs", "deploy", CALENDARS_JOB, *source, "--region", region, "--service-account", app_sa,
           "--env-vars-file", str(ENV), *(["--set-secrets", ",".join(secrets)] if secrets else []),
           "--command", "python", "--args=-m,insights.jobs,calendars", "--tasks", tasks, "--parallelism", tasks,
           "--max-retries", "0", "--task-timeout", "3h", "--memory", "1Gi", project=project)
    for member in (job_sa, app_sa):    # the schedule starts it as the job account; admins' "run now" as the app
        gcloud("run", "jobs", "add-iam-policy-binding", CALENDARS_JOB, "--region", region,
               f"--member=serviceAccount:{member}", "--role=roles/run.invoker", "--format=none", project=project)
    uri = f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/jobs/{CALENDARS_JOB}:run"
    when = "15 2 * * 1" if often == "weekly" else "15 2 * * *"
    exists = quiet(["gcloud", "scheduler", "jobs", "describe", CALENDARS_JOB, "--location", region, "--project", project]).returncode == 0
    gcloud("scheduler", "jobs", "update" if exists else "create", "http", CALENDARS_JOB, "--location", region,
           "--schedule", when, "--time-zone", tz, "--http-method", "POST", "--uri", uri,
           "--oauth-service-account-email", job_sa, project=project)
    old = f"{CALENDARS_JOB}-night"        # earlier versions had a 20-minute schedule and a separate nightly one
    if quiet(["gcloud", "scheduler", "jobs", "describe", old, "--location", region, "--project", project]).returncode == 0:
        gcloud("scheduler", "jobs", "delete", old, "--location", region, "--quiet", project=project)
    say(f"""
Done. The job checks every calendar in full at 2:15am {"each Monday" if often == "weekly" else "each night"} ({tz}),
putting in changes from Blackbaud and putting back classes someone deleted or edited. Whoever starts a run
from Admin → Class calendars hears when it's done.

It acts as each person with the web app's domain-wide delegation, which needs
  https://www.googleapis.com/auth/calendar.events
(already there if calendar invites are set up; otherwise Google Admin → Security → API controls →
Manage domain-wide delegation → the web app's entry), and, for the school's own colours,
  https://www.googleapis.com/auth/calendar.calendars
on the same entry (without it, events use Google's nearest colour).

Then in Insights: Admin → Class calendars. Try it on one person, then switch it on.""")


TASKS_JOB = "insights-tasks"


def tasks() -> None:
    """The tasks job (insights/tasks.py): long work people start in Insights, such as building next year's
    schedule, done on the server so nobody has to keep a page open, with its progress in Running now and a notice
    when it's done. Insights starts it when needed; there's no schedule. Runs as the web app."""
    project, region, _ = choose_project()
    app_sa, _job_sa = accounts(project, region)
    step("The tasks job")
    image = quiet(["gcloud", "run", "services", "describe", "canvas-insights", "--region", region, "--project", project,
                   "--format=value(spec.template.spec.containers[0].image)"]).stdout.strip()
    source = ["--image", image] if image else ["--source", str(ROOT)]
    secrets = _app_secrets(project, region)
    gcloud("run", "jobs", "deploy", TASKS_JOB, *source, "--region", region, "--service-account", app_sa,
           "--env-vars-file", str(ENV), *(["--set-secrets", ",".join(secrets)] if secrets else []),
           "--command", "python", "--args=-m,insights.jobs,tasks", "--tasks", "1", "--max-retries", "0",
           "--task-timeout", "30m", "--cpu", "2", "--memory", "2Gi", project=project)
    gcloud("run", "jobs", "add-iam-policy-binding", TASKS_JOB, "--region", region,
           f"--member=serviceAccount:{app_sa}", "--role=roles/run.invoker", "--format=none", project=project)
    say("""
Done. Schedule builds now run on the server, for up to 10 minutes, and whoever starts one can close the page:
Running now (in Insights' top bar) shows how far it has got, and they get a notice when it's done.""")


SIGNIN_JOB = "insights-signin"


def signin() -> None:
    """The sign-in job (insights/signin.py): the day's sign-in summary and alerts at a set time on weekdays, then a
    second look in the evening. Runs as the web app (it reads Blackbaud's attendance)."""
    project, region, _ = choose_project()
    env = read_env()
    tz = env.get("SETUP_TIMEZONE", "America/Los_Angeles")
    app_sa, job_sa = accounts(project, region)
    step("The sign-in job")
    image = quiet(["gcloud", "run", "services", "describe", "canvas-insights", "--region", region, "--project", project,
                   "--format=value(spec.template.spec.containers[0].image)"]).stdout.strip()
    source = ["--image", image] if image else ["--source", str(ROOT)]
    secrets = _app_secrets(project, region)
    when = ask("Time of the day's summary (24-hour, after sign-in closes)", env.get("SIGNIN_TIME", "09:30"), env="SIGNIN_TIME")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", when or "")
    if not m or int(m.group(1)) > 13 or int(m.group(2)) > 59:
        sys.exit("Give the summary's time like 09:30 (before 2pm). Run  python3 scripts/setup.py signin  to try again.")
    write_env({"SIGNIN_TIME": when})
    gcloud("run", "jobs", "deploy", SIGNIN_JOB, *source, "--region", region, "--service-account", app_sa,
           "--env-vars-file", str(ENV), *(["--set-secrets", ",".join(secrets)] if secrets else []),
           "--command", "python", "--args=-m,insights.jobs,signin", "--max-retries", "0", "--task-timeout", "15m", project=project)
    gcloud("run", "jobs", "add-iam-policy-binding", SIGNIN_JOB, "--region", region,
           f"--member=serviceAccount:{job_sa}", "--role=roles/run.invoker", "--format=none", project=project)
    uri = f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/jobs/{SIGNIN_JOB}:run"
    for name, cron in ((SIGNIN_JOB, f"{int(m.group(2))} {int(m.group(1))} * * 1-5"), (f"{SIGNIN_JOB}-evening", "30 18 * * 1-5")):
        exists = quiet(["gcloud", "scheduler", "jobs", "describe", name, "--location", region, "--project", project]).returncode == 0
        gcloud("scheduler", "jobs", "update" if exists else "create", "http", name, "--location", region,
               "--schedule", cron, "--time-zone", tz, "--http-method", "POST", "--uri", uri,
               "--oauth-service-account-email", job_sa, project=project)
    say(f"""
Done. On weekdays the job works out the day's sign-in at {when} ({tz}): the summary goes to the Slack channel
set on Records → Sign-in, and the people named for sign-in hear about students not signing in regularly. At
6:30pm it looks again, for late sign-ins.

Then in Insights: Records → Sign-in → Setup. Paste the key and secret of a Sign In App API client (Sign In App:
Manage → Integrations → API clients), choose the site and the student and staff groups, and switch it on.""")


def blackbaud() -> None:
    """Enter (or change) the SKY application's ID and secret and the
    subscription key, then redeploy. Insights' Blackbaud → Setup page walks
    through getting them, and shows this command at step 3."""
    project, region, _ = choose_project()
    env = read_env()
    tool = env.get("TOOL_BASE_URL", "https://<your Insights address>")
    step("Blackbaud's SKY API keys")
    say(f"""In SKY Developer (https://developer.blackbaud.com/apps), the application for Insights needs
   Website URL:   {tool}
   Redirect URI:  {tool}/blackbaud/callback
 Copy its Application ID and Application secret, and from My subscriptions the
 SKY API Standard Edition primary key. (Insights' Blackbaud → Setup page shows the same.)""")
    client_id = ask("Application ID", env.get("BLACKBAUD_CLIENT_ID", ""), env="BLACKBAUD_CLIENT_ID")
    secret = ask("Application secret (not shown as you type)", secret=True, env="BLACKBAUD_CLIENT_SECRET")
    key = ask("Subscription key (primary key; not shown)", secret=True, env="BLACKBAUD_SUBSCRIPTION_KEY")
    if not re.fullmatch(r"[0-9a-fA-F-]{20,}", client_id or "") or not secret or not key:
        sys.exit("The Application ID looks like 1a2b3c4d-…, and the secret and key can't be empty. "
                 "Run  python3 scripts/setup.py blackbaud  to try again.")
    app_sa, _ = accounts(project, region)
    for name, value in ((BLACKBAUD_SECRETS["BLACKBAUD_CLIENT_SECRET"], secret),
                        (BLACKBAUD_SECRETS["BLACKBAUD_SUBSCRIPTION_KEY"], key)):
        put_secret(project, name, value)
        gcloud("secrets", "add-iam-policy-binding", name, f"--member=serviceAccount:{app_sa}",
               "--role=roles/secretmanager.secretAccessor", "--format=none", project=project)
    write_env({"BLACKBAUD_CLIENT_ID": client_id})
    # Only the app gets them: the nightly job never reads Blackbaud.
    gcloud("run", "services", "update", "canvas-insights", "--region", region,
           "--update-env-vars", f"BLACKBAUD_CLIENT_ID={client_id}",
           "--update-secrets", ",".join(f"{k}={v}:latest" for k, v in BLACKBAUD_SECRETS.items()), project=project)
    say("\nDone. In Insights, open Blackbaud → Setup and carry on from step 4 (allow the application in "
        "your school's Blackbaud), then Connect.")


def docket() -> None:
    """Make the database Docket keeps to itself, tell the app about it, and
    (optionally) add the Google client people connect their calendars with."""
    project, region, _ = choose_project()
    env = read_env()
    tool = env.get("TOOL_BASE_URL", "https://<your Insights address>")
    step("Docket's own database")
    found = quiet(["gcloud", "firestore", "databases", "list", "--project", project, "--format=value(name)"]).stdout or ""
    if "docket" in [line.strip().rsplit("/", 1)[-1] for line in found.splitlines()]:
        say("  It's already there.")
    else:
        gcloud("firestore", "databases", "create", "--database=docket", f"--location={region}",
               "--type=firestore-native", project=project)
        gcloud("firestore", "backups", "schedules", "create", "--database=docket", "--recurrence=daily",
               "--retention=14d", project=project, check=False)
    values = {"DOCKET_DATABASE": "docket"}
    domains = ask("Your school's email domains, separated by spaces (blank: each person's own)",
                  env.get("DOCKET_DOMAINS", ""), env="DOCKET_DOMAINS")
    domains = " ".join((domains or "").replace(",", " ").split())
    if domains:
        values["DOCKET_DOMAINS"] = domains
    step("Google Calendar and Drive (optional)")
    say(f"""  Lets each person put their Docket due dates on their Google Calendar and attach Drive files.
  docs/DOCKET.md says how to make the client. Its redirect URI is:
     {tool}/docket/google/callback""")
    client_id = ask("Google OAuth client ID (blank to skip)", env.get("DOCKET_GOOGLE_CLIENT_ID", ""), env="DOCKET_GOOGLE_CLIENT_ID")
    more = []
    if client_id:
        secret = ask("Its client secret (not shown as you type)", secret=True, env="DOCKET_GOOGLE_CLIENT_SECRET")
        if not client_id.endswith(".apps.googleusercontent.com") or not secret:
            sys.exit("The client ID ends in .apps.googleusercontent.com, and the secret can't be empty. "
                     "Run  python3 scripts/setup.py docket  to try again.")
        app_sa, _ = accounts(project, region)
        name = DOCKET_SECRETS["DOCKET_GOOGLE_CLIENT_SECRET"]
        put_secret(project, name, secret)
        gcloud("secrets", "add-iam-policy-binding", name, f"--member=serviceAccount:{app_sa}",
               "--role=roles/secretmanager.secretAccessor", "--format=none", project=project)
        values["DOCKET_GOOGLE_CLIENT_ID"] = client_id
        more = ["--update-secrets", f"DOCKET_GOOGLE_CLIENT_SECRET={name}:latest"]
    write_env(values)
    # "^;^" lets a value hold commas (gcloud topic escaping).
    gcloud("run", "services", "update", "canvas-insights", "--region", region,
           "--update-env-vars", "^;^" + ";".join(f"{k}={v}" for k, v in values.items()), *more, project=project)
    say(f"""
Done. Next:
 1. In Insights, Settings -> What Insights does -> Docket: turn it on.
 2. To give Docket its own place in Canvas's left-hand menu, make its developer key:
    {tool}/lti/docket.json   (docs/DOCKET.md, step 3)""")


def demo() -> None:
    """The public demo: Insights against a pretend Canvas with invented people, open to anyone, in its own Cloud Run
    service with no secrets (deploy/demo.cloudbuild.yaml). Best in a Google Cloud project of its own."""
    step("A public demo")
    say("""  The demo runs on invented students and teachers (the same as scripts/demo.py), never a real Canvas,
  Blackbaud or Google. Anyone with the address can open it and pick someone to be, and it starts fresh every
  two hours. It gets none of your school's settings or secrets. Use a project of its own if you can.""")
    project, region, _ = choose_project()
    if not ASSUME_YES and ask("Deploy the public demo to this project? (yes/no)", "no").strip().lower() not in ("y", "yes"):
        sys.exit("Nothing deployed.")
    gcloud("services", "enable", "run.googleapis.com", "cloudbuild.googleapis.com", "artifactregistry.googleapis.com",
           project=project)
    if quiet(["gcloud", "artifacts", "repositories", "describe", "insights-demo", "--location", region,
              "--project", project]).returncode != 0:
        gcloud("artifacts", "repositories", "create", "insights-demo", "--repository-format=docker",
               "--location", region, project=project)
    root = Path(__file__).resolve().parent.parent
    run(["gcloud", "builds", "submit", str(root), "--config", str(root / "deploy" / "demo.cloudbuild.yaml"),
         "--substitutions", f"_REGION={region}", "--project", project, "--quiet"])
    url = quiet(["gcloud", "run", "services", "describe", "insights-demo", "--region", region, "--project", project,
                 "--format=value(status.url)"]).stdout.strip()
    if url:
        gcloud("run", "services", "update", "insights-demo", "--region", region,
               "--update-env-vars", f"DEMO_BASE_URL={url}", project=project)
    say(f"\nThe demo is at {url or 'the insights-demo service (Cloud Run)'}. To take it down: "
        f"gcloud run services delete insights-demo --region {region} --project {project}")


def public() -> None:
    """A school address for the links people open outside Canvas (the families' catalog link, calendar
    links, the logo in emails), through the Cloudflare Worker in deploy/cloudflare/. docs/PUBLIC-ADDRESS.md."""
    project, region, _ = choose_project()
    env = read_env()
    tool = env.get("TOOL_BASE_URL", "https://<your Insights address>")
    step("Insights' public address")
    say(f"""  1. In Cloudflare (the domain's DNS has to be there): Workers & Pages → Create → Worker. Name it
     insights-public, Deploy, then Edit code: paste deploy/cloudflare/public-worker.js and Deploy.
  2. The Worker's Settings → Variables and Secrets → Add: INSIGHTS_ORIGIN = {tool}
  3. Its Settings → Domains & Routes → Add → Custom domain: the address you'll give below (say
     insights.yourschool.org). Cloudflare makes the DNS record and the certificate.
  (Or, with Cloudflare's command-line tool: edit deploy/cloudflare/wrangler.toml, then  npx wrangler deploy  there.)""")
    address = ask("The public address, like https://insights.yourschool.org (blank to remove it)",
                  env.get("PUBLIC_BASE_URL", ""), env="PUBLIC_BASE_URL").strip().rstrip("/")
    if address and not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}", address.lower()):
        sys.exit("It looks like https://insights.yourschool.org (https, no path). Run  python3 scripts/setup.py public  to try again.")
    write_env({"PUBLIC_BASE_URL": address})
    change = ["--update-env-vars", f"PUBLIC_BASE_URL={address}"] if address else ["--remove-env-vars", "PUBLIC_BASE_URL"]
    gcloud("run", "services", "update", "canvas-insights", "--region", region, *change, project=project)
    for job in ("insights-nightly", "insights-notices"):   # their emails carry the logo
        gcloud("run", "jobs", "update", job, "--region", region, *change, project=project, check=False)
    if not address:
        say("\nRemoved. Links opened outside Canvas use Insights' own address again.")
        return
    reached = False
    if not DRY:
        try:
            with urllib.request.urlopen(f"{address}/health", timeout=20) as resp:
                reached = bool(json.loads(resp.read().decode()).get("ok"))
        except Exception:  # noqa: BLE001
            reached = False
    say(f"""
Done. {'It answers.' if reached or DRY else "It doesn't answer yet: a new custom domain can take a few minutes. Check the Worker's variable and custom domain if it doesn't come up."}
The families' catalog link and new calendar links now use {address}; links already handed out keep working.
Run the setup check (Insights → Settings → Getting started and admins) to confirm.""")


def healthy(tool: str) -> bool:
    if DRY:
        return True
    try:
        with urllib.request.urlopen(f"{tool}/health", timeout=20) as resp:
            return json.loads(resp.read().decode()).get("ok") is True
    except Exception:  # noqa: BLE001
        return False


def canvas_keys(project: str, region: str, tool: str) -> bool:
    """Walk a Canvas admin through the two developer keys. Returns whether
    the IDs were entered."""
    step("5. Canvas developer keys (a Canvas admin, about 15 minutes)")
    say(f"""
In Canvas: Admin → (your root account) → Developer Keys.

A. + Developer Key → + LTI Key
   Key Name: Insights
   Redirect URIs: {tool}/lti/launch
   Method: Enter URL, and paste: {tool}/lti/config.json
   Save, switch the key ON, and note its client ID (the number in Details).

B. + Developer Key → + API Key
   Key Name: Insights      Owner Email: whoever looks after Insights
   Redirect URIs: {tool}/oauth/callback
   Enforce Scopes (recommended): turn it on and tick each of these
   (docs/SETUP.md, step 2, says which feature uses which):""")
    for s in scopes():
        say(f"     {s}")
    say("""   Also tick Allow Include Parameters.
   Save, switch the key ON, and note its client ID and its secret (Details → Show Key).
""")
    lti = ask("LTI key's client ID (leave blank to do this later)", env="LTI_CLIENT_ID")
    if not lti:
        say("  Later: run  python3 scripts/setup.py canvas")
        return False
    api = ask("API key's client ID", env="API_CLIENT_ID")
    secret = ask("API key's secret (not shown as you type)", secret=True, env="API_CLIENT_SECRET")
    if not (lti.isdigit() and api.isdigit() and secret):
        sys.exit("Client IDs are numbers, and the secret can't be empty. Run  python3 scripts/setup.py canvas  to try again.")
    enforced = yes("Did you turn on Enforce Scopes on the API key?", True, env="ENFORCE_SCOPES")
    write_env({"LTI_CLIENT_ID": lti, "API_CLIENT_ID": api})
    set_scopes(enforced)
    put_secret(project, SECRETS["API_CLIENT_SECRET"], secret)
    return True


def setup(only_canvas: bool = False) -> None:
    project, region, number = choose_project()
    env = read_env()
    tool = env.get("TOOL_BASE_URL") or f"https://canvas-insights-{number}.{region}.run.app"
    if not only_canvas:
        canvas_url = ask("Your Canvas address", env.get("CANVAS_BASE_URL", "https://yourschool.instructure.com"),
                         env="CANVAS_BASE_URL").rstrip("/")
        if not re.match(r"^https://[^/]+$", canvas_url):
            sys.exit("Your Canvas address looks like https://yourschool.instructure.com")
        timezone = ask("Your school's time zone (for the nightly job)", env.get("SETUP_TIMEZONE", "America/Los_Angeles"),
                       env="TIMEZONE")
        enable_services(project)
        database = firestore(project, region)
        app_sa, job_sa = service_accounts(project)
        build_access(project, number)
        make_secrets(project, app_sa)
        step("4. Deploying Insights (a few minutes the first time)")
        values = {"TOOL_BASE_URL": tool, "CANVAS_BASE_URL": canvas_url, "SETUP_REGION": region, "SETUP_TIMEZONE": timezone,
                  "LTI_CLIENT_ID": env.get("LTI_CLIENT_ID") or PENDING, "API_CLIENT_ID": env.get("API_CLIENT_ID") or PENDING}
        if database:
            values["FIRESTORE_DATABASE"] = database
        write_env(values)
        deploy_app(project, region, app_sa)
        say(f"  Insights is at {tool}" + ("" if healthy(tool) else "  (it isn't answering yet; give it a minute)"))
    else:
        app_sa, job_sa = (f"{APP_SA}@{project}.iam.gserviceaccount.com", f"{JOB_SA}@{project}.iam.gserviceaccount.com")
        timezone = env.get("SETUP_TIMEZONE", "America/Los_Angeles")
    env = read_env()
    entered = False
    if only_canvas or env.get("LTI_CLIENT_ID") in ("", PENDING):
        entered = canvas_keys(project, region, tool)
        if entered:
            step("Saving the Canvas keys")
            deploy_app(project, region, app_sa)
    if not only_canvas:
        deploy_job(project, region, job_sa, timezone, app_sa)
    step("7. What's left")
    if read_env().get("LTI_CLIENT_ID") in ("", PENDING):
        say("  - Make the Canvas keys:  python3 scripts/setup.py canvas")
    say(f"""  - Install it in Canvas: in an account or sub-account, Settings → Apps → View App Configurations
    → + App → By Client ID, paste the LTI key's client ID, Submit, Install.
  - Open Insights from Canvas's left-hand menu as a Canvas admin. Home says "Finish setting up
    Insights": follow Getting started (Settings → Getting started and admins) for your school's name, logo and
    color, admins, who runs each part, and the setup check.
  - Optional (docs/SETUP.md): calendar invites, the summary email, BigQuery dashboards, backups.

Insights: {tool}
Your settings: {ENV}  (keep this folder; Cloud Shell keeps your home folder)
To update later:  python3 {ROOT / "scripts" / "setup.py"} update""")


def changelog_since(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text()
    parts = re.split(r"(?m)^## ", text)[1:]
    out = []
    for p in parts:
        tag = p.split()[0]
        if tag.lstrip("v") == version.lstrip("v"):
            break
        out.append("## " + p.strip())
    return "\n\n".join(out)


def current_version() -> str:
    m = re.search(r'__version__ = "([^"]+)"', (ROOT / "insights" / "__init__.py").read_text())
    return m.group(1) if m else "0"


def update(target: str | None) -> None:
    project, region, number = choose_project()
    before = current_version()
    run(["git", "-C", str(ROOT), "fetch", "--tags", "--quiet"])
    if not target:
        tags = quiet(["git", "-C", str(ROOT), "tag", "--list", "v*", "V*", "--sort=-v:refname"]).stdout.split()
        target = tags[0] if tags else "main"
    run(["git", "-C", str(ROOT), "checkout", "--quiet", target])
    if target == "main":
        run(["git", "-C", str(ROOT), "pull", "--quiet"])
    notes = changelog_since(before)
    if notes:
        step(f"What's changed since {before}")
        say(notes)
        say("\nDo any 'Upgrading' step above that applies (in Canvas, for example).")
    if not yes(f"Deploy {target} now?", True, env="CONFIRM"):
        return
    env = read_env()
    build_access(project, number)
    app_sa, job_sa = accounts(project, region)
    deploy_app(project, region, app_sa)
    deploy_job(project, region, job_sa, env.get("SETUP_TIMEZONE", "America/Los_Angeles"), app_sa)
    say("\nUpdated. Run the setup check: Insights → Settings → Getting started and admins → Run the setup check.")


DEPLOY_SA = "insights-deploy"
RELEASE_TAGS = r"^[vV][0-9]+\.[0-9]+\.[0-9]+$"


def _github_repo() -> tuple[str, str]:
    url = quiet(["git", "-C", str(ROOT), "remote", "get-url", "origin"]).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", url)
    return (m.group(1), m.group(2)) if m else ("", "")


def _runs_as(project: str, region: str, kind: str, name: str, number: str) -> str:
    fmt = ("spec.template.spec.serviceAccountName" if kind == "services"
           else "spec.template.spec.template.spec.serviceAccountName")
    found = quiet(["gcloud", "run", kind, "describe", name, "--region", region, "--project", project,
                   f"--format=value({fmt})"]).stdout.strip()
    return found or f"{number}-compute@developer.gserviceaccount.com"  # Cloud Run's default


def autodeploy() -> None:
    """A Cloud Build trigger that deploys each new release (or each change to
    main) from GitHub, using deploy/cloudbuild.yaml."""
    project, region, number = choose_project()
    step("Deploy automatically from GitHub")
    say("Cloud Build can redeploy Insights whenever there's something new on GitHub. It keeps your")
    say("settings and secrets as they are; only the code changes.")
    say("  1. each new release (recommended: you decide when, by publishing a release on GitHub)")
    say("  2. every change to main (live within minutes of each merge)")
    when = ask("Which", "1", env="AUTODEPLOY")
    on_main = when.strip() == "2"
    owner, name = _github_repo()
    owner = ask("GitHub owner of your copy of Insights", owner, env="GITHUB_OWNER")
    name = ask("GitHub repository name", name or "canvas-insights", env="GITHUB_REPO")
    if not owner:
        sys.exit("Say which GitHub repository to deploy from.")

    step("An account for deploying")
    email = f"{DEPLOY_SA}@{project}.iam.gserviceaccount.com"
    if quiet(["gcloud", "iam", "service-accounts", "describe", email, "--project", project]).returncode != 0:
        gcloud("iam", "service-accounts", "create", DEPLOY_SA, "--display-name=Insights deploys", project=project)
    for role in ("roles/run.developer", "roles/artifactregistry.writer", "roles/logging.logWriter"):
        gcloud("projects", "add-iam-policy-binding", project, f"--member=serviceAccount:{email}",
               f"--role={role}", "--condition=None", "--format=none", project=project)
    runs_as = {_runs_as(project, region, "services", "canvas-insights", number),
               _runs_as(project, region, "jobs", "insights-nightly", number)}
    for sa in sorted(runs_as):  # it deploys as the accounts Insights already runs as
        gcloud("iam", "service-accounts", "add-iam-policy-binding", sa, f"--member=serviceAccount:{email}",
               "--role=roles/iam.serviceAccountUser", "--format=none", project=project)
    if quiet(["gcloud", "artifacts", "repositories", "describe", "cloud-run-source-deploy", "--location", region,
              "--project", project]).returncode != 0:
        gcloud("artifacts", "repositories", "create", "cloud-run-source-deploy", "--repository-format=docker",
               f"--location={region}", project=project)

    step("Connect GitHub (once, in your browser)")
    say(f"  Open https://console.cloud.google.com/cloud-build/triggers;region=global/connect?project={project}")
    say("  Choose GitHub (Cloud Build GitHub App), sign in, install the app on")
    say(f"  {owner}/{name} only, tick it, and choose Connect. Skip creating a trigger there: this script does it.")
    if not DRY and not ASSUME_YES:
        input("  Press Enter once it says the repository is connected: ")

    step("The trigger")
    trigger = "insights-deploy"
    if quiet(["gcloud", "builds", "triggers", "describe", trigger, "--project", project]).returncode == 0:
        gcloud("builds", "triggers", "delete", trigger, project=project)
    gcloud("builds", "triggers", "create", "github", f"--name={trigger}", f"--repo-owner={owner}",
           f"--repo-name={name}", f"--branch-pattern=^main$" if on_main else f"--tag-pattern={RELEASE_TAGS}",
           "--build-config=deploy/cloudbuild.yaml", f"--service-account=projects/{project}/serviceAccounts/{email}",
           f"--substitutions=_REGION={region}",
           "--description=Deploys Insights " + ("on each change to main" if on_main else "on each release"),
           "--include-logs-with-status", project=project)
    say("\nDone. " + ("Each change merged to main" if on_main else "Each release you publish on GitHub (tagged like v1.2.0)")
        + " now redeploys the app and the nightly job.")
    say(f"Watch them under Cloud Build → History: https://console.cloud.google.com/cloud-build/builds?project={project}")
    say("Read the changelog before each release for any step needed in Canvas, and run the setup check after.")
    say("Changing settings (deploy/env.yaml) still uses the manual deploy commands in docs/SETUP.md.")


def main(argv: list[str] | None = None) -> None:
    global DRY, ASSUME_YES
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("action", nargs="?", default="setup", choices=["setup", "canvas", "update", "autodeploy", "notices", "blackbaud", "docket", "public", "demo", "calendars", "signin", "tasks"])
    parser.add_argument("version", nargs="?", help="for update: a release tag, like v1.2.0")
    parser.add_argument("--dry-run", action="store_true", help="print the commands without running them")
    parser.add_argument("--yes", action="store_true", help="take the defaults instead of asking")
    a = parser.parse_args(argv)
    DRY, ASSUME_YES = a.dry_run, a.yes
    if a.action == "update":
        update(a.version)
    elif a.action == "autodeploy":
        autodeploy()
    elif a.action == "notices":
        notices()
    elif a.action == "blackbaud":
        blackbaud()
    elif a.action == "docket":
        docket()
    elif a.action == "public":
        public()
    elif a.action == "demo":
        demo()
    elif a.action == "calendars":
        calendars()
    elif a.action == "signin":
        signin()
    elif a.action == "tasks":
        tasks()
    else:
        setup(only_canvas=a.action == "canvas")


if __name__ == "__main__":
    main()
