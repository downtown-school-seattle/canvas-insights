# Keeping the code safe: a checklist

Insights reads student records from Canvas, Blackbaud and Google, so whoever
can change its code can, in effect, reach that data. The repository already
does its part (below). These settings are the rest, and only someone with
admin rights on GitHub or the Google Cloud project can change them. Each takes
a few minutes.

## Already in the code

- Pull requests from anyone, including forks, run the tests with read-only
  access and no secrets (`pull_request`, never `pull_request_target`), and
  can't deploy.
- Deploys happen in Google Cloud Build, from GitHub only, with an account that
  can update Cloud Run and push images and nothing else.
- No secrets in the repository: `deploy/env.yaml` and keys stay in Cloud Shell
  and Secret Manager.
- Every package a build installs is exact and checked: Python from
  `requirements.txt` with hashes (`--require-hashes`), the new look from
  `frontend/package-lock.json` (`npm ci`), GitHub Actions by commit. A changed
  or tampered package fails the build instead of shipping. Tests keep it that
  way (`tests/test_dependencies.py`).
- Dependabot proposes updates each week as pull requests, so new versions go
  through the same checks as any change.
- The app runs as an unprivileged user in its container.

## 1. Decide what puts code into production (most important)

Today, if the trigger deploys on every change to `main`, anything merged is
live within minutes. Two ways to put a person in the way:

- **Deploy on releases (recommended).** In Cloud Shell,
  `python3 scripts/setup.py autodeploy` and choose **1. each new release**. Code
  can still land on `main`; it goes live only when you publish a release on
  GitHub (tagged like `v1.3.0`). Then add a **tag ruleset** (below) so only you
  can make those tags. Claude's sessions can't push tags, so they can merge but
  never deploy.
- **Or keep deploying from `main` and require approval in Cloud Build:** Cloud
  Build → Triggers → the Insights trigger → **Require approval**. Each build
  then waits for someone with the Cloud Build Approver role.

## 2. Protect `main` and release tags (GitHub → Settings → Rules → Rulesets)

**Branch ruleset**, targeting the default branch:

- [ ] Restrict deletions
- [ ] Block force pushes
- [ ] Require a pull request before merging. Required approvals: 0 if you
      work alone (the pull request still leaves a record and runs the
      checks); 1 if you want a person to approve every change, including
      Claude's (Claude then can't merge on its own).
- [ ] Require status checks to pass: **test**, **frontend**, **quality**
- [ ] Bypass list: empty, or only you, for emergencies

**Tag ruleset**, targeting `v*`, if you deploy on releases:

- [ ] Restrict creations, updates and deletions, with only you on the bypass list

## 3. Accounts and access

- [ ] Two-factor sign-in on every account with write access, including both
      of yours (DTS and personal). Better: a passkey or security key.
- [ ] Settings → Collaborators and teams: only people who need write access.
- [ ] Settings → GitHub Apps and Integrations (and the organization's
      installed apps): remove any that don't need this repository. Any app or
      AI tool with write access can change the code, so give it only what it
      needs.
- [ ] Your personal access tokens (GitHub → Settings → Developer settings):
      fine-grained, limited to the repositories they need, with an expiry.
- [ ] Google Cloud → IAM: only the people who run Insights hold Owner, Editor,
      Cloud Build or Cloud Run roles on the project; two-step verification on
      their Google accounts.

## 4. GitHub's free security features (Settings → Code security)

- [ ] Dependabot alerts and Dependabot security updates
- [ ] Secret scanning, with push protection (blocks a commit that contains a key)
- [ ] Code scanning: CodeQL, **Default** setup
- [ ] Private vulnerability reporting (pairs with `SECURITY.md`)

## 5. Actions (Settings → Actions → General)

- [ ] Fork pull request workflows: **Require approval for all external contributors**
- [ ] Workflow permissions: **Read repository contents and packages
      permissions**, and leave "Allow GitHub Actions to create and approve pull
      requests" off

## When a Dependabot pull request arrives

Read what changed (the pull request links each package's notes), let the
checks run, and merge it like any change. For Python, Dependabot updates
`requirements.in` and `requirements.txt` together. To update by hand:
`pip install pip-tools`, then
`pip-compile --generate-hashes --strip-extras --allow-unsafe requirements.in`.
