"""scripts/setup.py, run against a pretend gcloud that records each call."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["GCLOUD_LOG"], "a") as f:
    f.write(json.dumps(args) + "\n")
state = os.environ["GCLOUD_STATE"]
existing = set(open(state).read().split()) if os.path.exists(state) else set()
def remember(x):
    with open(state, "a") as f: f.write(x + "\n")
a = " ".join(args)
if a.startswith("config get-value project"): print("hill-insights")
elif a.startswith("projects describe"): print("123456")
elif a.startswith("firestore databases list"): print(os.environ.get("FAKE_DBS", ""))
elif args[:3] == ["iam", "service-accounts", "describe"] or args[:2] == ["secrets", "describe"] or args[:3] == ["scheduler", "jobs", "describe"]:
    sys.exit(0 if args[3 if args[0] != "secrets" else 2] in existing else 1)
elif args[:3] == ["iam", "service-accounts", "create"]: remember(args[3] + "@hill-insights.iam.gserviceaccount.com")
elif args[:2] == ["secrets", "create"]: remember(args[2]); sys.stdin.read()
elif args[:3] == ["secrets", "versions", "add"]: sys.stdin.read()
elif args[:3] == ["scheduler", "jobs", "create"]: remember(args[4])
elif args[:2] == ["builds", "get-default-service-account"]:
    print("projects/hill-insights/serviceAccounts/123456-compute@developer.gserviceaccount.com")
elif args[:2] == ["projects", "get-iam-policy"]: print("roles/run.builder" if "builder" in existing else "")
elif args[:2] == ["projects", "add-iam-policy-binding"] and "--role=roles/run.builder" in args: remember("builder")
'''


@pytest.fixture
def env(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gcloud").write_text(FAKE)
    (bin_ / "gcloud").chmod(0o755)
    repo = tmp_path / "repo"
    (repo / "deploy").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "insights").mkdir()
    for p in ("scripts/setup.py", "deploy/env.example.yaml", "CHANGELOG.md", "insights/__init__.py"):
        (repo / p).write_text((ROOT / p).read_text())
    e = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "GCLOUD_LOG": str(tmp_path / "log"),
         "GCLOUD_STATE": str(tmp_path / "state"), "INSIGHTS_CANVAS_BASE_URL": "https://hill.instructure.com",
         "INSIGHTS_PERMISSION_WAIT": "0"}
    return repo, e, tmp_path


def run(repo, e, *args, **extra):
    r = subprocess.run([sys.executable, str(repo / "scripts/setup.py"), *args, "--yes"], env={**e, **extra},
                       text=True, capture_output=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def calls(tmp):
    import json

    return [json.loads(line) for line in (tmp / "log").read_text().splitlines()]


def test_first_run_sets_up_everything_without_canvas_yet(env):
    repo, e, tmp = env
    out = run(repo, e)
    c = [" ".join(x) for x in calls(tmp)]
    assert any(x.startswith("services enable run.googleapis.com") for x in c)
    assert any(x.startswith("firestore databases create --location=us-west1 --type=firestore-native") for x in c)
    assert any(x.startswith("iam service-accounts create canvas-insights") for x in c)
    assert any(x.startswith("secrets create insights-tool-key") for x in c)
    grant = "projects add-iam-policy-binding hill-insights --member=serviceAccount:123456-compute@developer.gserviceaccount.com --role=roles/run.builder"
    assert any(x.startswith(grant) for x in c)
    assert c.index(next(x for x in c if x.startswith(grant))) < c.index(next(x for x in c if x.startswith("run deploy")))
    deploy = next(x for x in calls(tmp) if x[:2] == ["run", "deploy"])
    assert "--allow-unauthenticated" in deploy and "canvas-insights@hill-insights.iam.gserviceaccount.com" in deploy
    assert "--session-affinity" in deploy         # each person's read of Canvas stays on one instance
    assert any(x.startswith("scheduler jobs create http insights-nightly") for x in c)
    text = (repo / "deploy/env.yaml").read_text()
    assert 'TOOL_BASE_URL: "https://canvas-insights-123456.us-west1.run.app"' in text
    assert 'LTI_CLIENT_ID: "pending-canvas-setup"' in text and "hill.instructure.com" in text
    assert "python3 scripts/setup.py canvas" in out and "/lti/config.json" in out


def test_canvas_keys_then_a_rerun_skips_whats_done(env):
    repo, e, tmp = env
    run(repo, e)
    run(repo, e, "canvas", INSIGHTS_LTI_CLIENT_ID="10000000000011", INSIGHTS_API_CLIENT_ID="10000000000012",
        INSIGHTS_API_CLIENT_SECRET="s3cret", INSIGHTS_ENFORCE_SCOPES="y")
    text = (repo / "deploy/env.yaml").read_text()
    assert 'LTI_CLIENT_ID: "10000000000011"' in text and 'API_CLIENT_ID: "10000000000012"' in text
    assert "url:GET|/api/v1/courses/:course_id/modules" in text  # the scopes block
    assert "s3cret" not in text and "s3cret" not in (tmp / "log").read_text()
    (tmp / "log").write_text("")
    run(repo, e)  # everything exists now
    c = [" ".join(x) for x in calls(tmp)]
    assert not any(x.startswith(("iam service-accounts create", "secrets create")) for x in c)
    assert not any("roles/run.builder" in x and "add-iam-policy-binding" in x for x in c)  # already granted
    assert any(x.startswith("scheduler jobs update http") for x in c)


def test_a_datastore_mode_project_gets_its_own_database(env):
    repo, e, tmp = env
    run(repo, e, FAKE_DBS="projects/p/databases/(default)\tDATASTORE_MODE")
    c = [" ".join(x) for x in calls(tmp)]
    assert any(x.startswith("firestore databases create --database=insights") for x in c)
    assert 'FIRESTORE_DATABASE: "insights"' in (repo / "deploy/env.yaml").read_text()


def test_dry_run_changes_nothing(env):
    repo, e, tmp = env
    out = subprocess.run([sys.executable, str(repo / "scripts/setup.py"), "--dry-run", "--yes"], env={**e, "INSIGHTS_PROJECT": "x"},
                         text=True, capture_output=True, timeout=60).stdout
    assert "gcloud run deploy canvas-insights" in out and not (repo / "deploy/env.yaml").exists()


def test_autodeploy_makes_a_release_trigger(env):
    repo, e, tmp = env
    out = run(repo, e, "autodeploy", INSIGHTS_GITHUB_OWNER="hill-school", INSIGHTS_GITHUB_REPO="canvas-insights")
    c = [" ".join(x) for x in calls(tmp)]
    sa = "insights-deploy@hill-insights.iam.gserviceaccount.com"
    assert any(x.startswith("iam service-accounts create insights-deploy") for x in c)
    for role in ("roles/run.developer", "roles/artifactregistry.writer"):
        assert any(f"--member=serviceAccount:{sa} --role={role}" in x for x in c)
    # It may act as the accounts the app and job already run as (Cloud Run's default here).
    assert any(x.startswith("iam service-accounts add-iam-policy-binding 123456-compute@developer.gserviceaccount.com")
               and "roles/iam.serviceAccountUser" in x for x in c)
    trig = next(x for x in c if x.startswith("builds triggers create github"))
    assert "--repo-owner=hill-school" in trig and "--tag-pattern=^[vV][0-9]+" in trig
    assert "--build-config=deploy/cloudbuild.yaml" in trig and "_REGION=us-west1" in trig
    assert "release" in out


def test_autodeploy_on_main(env):
    repo, e, tmp = env
    run(repo, e, "autodeploy", INSIGHTS_GITHUB_OWNER="hill-school", INSIGHTS_AUTODEPLOY="2")
    trig = next(" ".join(x) for x in calls(tmp) if x[:3] == ["builds", "triggers", "create"])
    assert "--branch-pattern=^main$" in trig


def test_cloudbuild_file_updates_without_touching_settings():
    text = (ROOT / "deploy/cloudbuild.yaml").read_text()
    assert '"services", "update"' in text and '"jobs", "update"' in text
    assert "env-vars" not in text and "set-secrets" not in text


def test_setup_adds_the_notices_job_the_app_may_start(env):
    repo, e, tmp = env
    run(repo, e)
    c = [" ".join(x) for x in calls(tmp)]
    job = next(x for x in c if x.startswith("run jobs deploy insights-notices"))
    assert "--args=-m,insights.jobs,notices" in job and "insights-nightly@hill-insights" in job
    assert any(x.startswith("run jobs add-iam-policy-binding insights-notices")
               and "canvas-insights@hill-insights" in x and "roles/run.invoker" in x for x in c)
    (tmp / "log").write_text("")
    run(repo, e, "notices")
    assert any(" ".join(x).startswith("run jobs deploy insights-notices") for x in calls(tmp))


def test_cloudbuild_updates_the_notices_job_when_there_is_one():
    text = (ROOT / "deploy/cloudbuild.yaml").read_text()
    assert "_NOTICES: insights-notices" in text and "jobs update ${_NOTICES}" in text


def test_docket_gets_its_own_database_and_nothing_else_changes(env):
    repo, e, tmp = env
    run(repo, e)
    (tmp / "log").write_text("")
    out = run(repo, e, "docket", INSIGHTS_DOCKET_DOMAINS="school.org, other.org")
    c = [" ".join(x) for x in calls(tmp)]
    assert any(x.startswith("firestore databases create --database=docket") for x in c)
    assert any("--update-env-vars ^;^DOCKET_DATABASE=docket;DOCKET_DOMAINS=school.org other.org" in x for x in c)
    assert not any(x.startswith(("run deploy", "secrets")) for x in c)
    text = (repo / "deploy/env.yaml").read_text()
    assert 'DOCKET_DATABASE: "docket"' in text and "/lti/docket.json" in out


def test_a_public_address_goes_on_the_app_and_its_jobs(env):
    repo, e, tmp = env
    run(repo, e)
    (tmp / "log").write_text("")
    out = run(repo, e, "public", INSIGHTS_PUBLIC_BASE_URL="https://insights.hill.test/")
    c = [" ".join(x) for x in calls(tmp)]
    for name in ("run services update canvas-insights", "run jobs update insights-nightly", "run jobs update insights-notices"):
        assert any(x.startswith(name) and "--update-env-vars PUBLIC_BASE_URL=https://insights.hill.test" in x for x in c), name
    assert not any(x.startswith(("run deploy", "secrets")) for x in c)
    assert 'PUBLIC_BASE_URL: "https://insights.hill.test"' in (repo / "deploy/env.yaml").read_text()
    assert "public-worker.js" in out


def test_a_public_address_must_be_https_with_no_path(env):
    repo, e, tmp = env
    r = subprocess.run([sys.executable, str(repo / "scripts/setup.py"), "public", "--yes"], text=True, capture_output=True,
                       env={**e, "INSIGHTS_PUBLIC_BASE_URL": "http://insights.hill.test/x"}, timeout=60)
    assert r.returncode != 0 and "https://insights.yourschool.org" in r.stderr


def test_the_public_demo_is_its_own_service_with_nothing_of_the_school(env):
    repo, e, tmp = env
    out = run(repo, e, "demo")
    c = [" ".join(x) for x in calls(tmp)]
    build = next(x for x in c if x.startswith("builds submit"))
    assert "demo.cloudbuild.yaml" in build
    assert not any("canvas-insights" in x or x.startswith(("secrets", "run deploy")) for x in c)
    assert "insights-demo" in out
    cb = (ROOT / "deploy/demo.cloudbuild.yaml").read_text()
    assert "--allow-unauthenticated" in cb and '"--max-instances", "1"' in cb and "--set-secrets" not in cb
    df = (ROOT / "deploy/demo.Dockerfile").read_text()
    assert "scripts.demo:app" in df and "--workers 1" in df and "COPY tests/__init__.py" in df
    # The school's own image still leaves the demo and the fakes out.
    assert {"tests", "scripts"} <= set((ROOT / ".dockerignore").read_text().split())
    assert "tests" not in (ROOT / "deploy/demo.Dockerfile.dockerignore").read_text().split()


def test_calendars_adds_the_class_calendars_job_and_its_schedules(env):
    repo, e, tmp = env
    run(repo, e)
    (tmp / "log").write_text("")
    out = run(repo, e, "calendars", INSIGHTS_CALENDARS_TASKS="3")
    c = [" ".join(x) for x in calls(tmp)]
    job = next(x for x in c if x.startswith("run jobs deploy insights-calendars"))
    assert "--args=-m,insights.jobs,calendars" in job and "canvas-insights@hill-insights" in job
    assert "--tasks 3" in job and "--parallelism 3" in job and "--max-retries 0" in job
    for who in ("insights-nightly@hill-insights", "canvas-insights@hill-insights"):
        assert any(x.startswith("run jobs add-iam-policy-binding insights-calendars") and who in x for x in c), who
    assert any(x.startswith("scheduler jobs create http insights-calendars ") and "15 2 * * *" in x for x in c)
    assert not any("*/20" in x or "insights-calendars-night" in x for x in c if x.startswith("scheduler jobs create"))
    assert any("--task-timeout 3h" in x for x in c if x.startswith("run jobs deploy insights-calendars"))
    assert not any(x.startswith(("run deploy", "secrets create")) for x in c)
    assert "calendar.events" in out
    (tmp / "log").write_text("")
    run(repo, e, "calendars", INSIGHTS_CALENDARS_SCHEDULE="weekly")
    c = [" ".join(x) for x in calls(tmp)]
    assert any(x.startswith("scheduler jobs") and "insights-calendars " in x and "15 2 * * 1" in x for x in c)


def test_cloudbuild_updates_the_accounts_and_calendars_jobs_when_there_are():
    text = (ROOT / "deploy/cloudbuild.yaml").read_text()
    assert "for j in insights-accounts insights-calendars insights-signin insights-tasks" in text
    assert '"--session-affinity"' in text


def test_signin_adds_the_sign_in_job_at_the_schools_time(env):
    repo, e, tmp = env
    run(repo, e)
    (tmp / "log").write_text("")
    out = run(repo, e, "signin", INSIGHTS_SIGNIN_TIME="09:45")
    c = [" ".join(x) for x in calls(tmp)]
    job = next(x for x in c if x.startswith("run jobs deploy insights-signin"))
    assert "--args=-m,insights.jobs,signin" in job and "canvas-insights@hill-insights" in job
    assert any(x.startswith("scheduler jobs create http insights-signin ") and "45 9 * * 1-5" in x for x in c)
    assert any(x.startswith("scheduler jobs create http insights-signin-evening") and "30 18 * * 1-5" in x for x in c)
    assert "API clients" in out


def test_tasks_adds_the_job_long_work_runs_in(env):
    repo, e, tmp = env
    run(repo, e)
    (tmp / "log").write_text("")
    out = run(repo, e, "tasks")
    c = [" ".join(x) for x in calls(tmp)]
    job = next(x for x in c if x.startswith("run jobs deploy insights-tasks"))
    assert "--args=-m,insights.jobs,tasks" in job and "canvas-insights@hill-insights" in job and "--memory 2Gi" in job
    assert any(x.startswith("run jobs add-iam-policy-binding insights-tasks") and "run.invoker" in x for x in c)
    assert not any(x.startswith("scheduler jobs") for x in c)          # Insights starts it; no schedule
    assert "Running now" in out
