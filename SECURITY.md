# Security

Insights handles student information, so please report security problems
privately rather than in a public issue: use GitHub's **Report a
vulnerability** (Security tab → Advisories), or email the maintainer listed
on the repository.

Say what you found, how to reproduce it, and which version (release tag or
commit) you're running. We'll acknowledge it when we can and fix what we
can; this is a volunteer project with no response-time commitment (see
Support in the README).

## What Insights does to protect data

* Veracross (when chosen) is read-only: Insights sends only GET requests to
  its Data API, asks for four list scopes, and stores the OAuth client ID
  and secret sealed with the session secret, never shown again.
* Sign-in is Canvas's: each launch is verified (signature, audience,
  issuer, expiry, nonce, deployment) and tied to the browser that started
  it, and the Canvas token must belong to the person who launched.
  Outside tokens (Canvas, Blackbaud, Slack) are encrypted, each with its
  own key derived from `SESSION_SECRET`.
* Every change needs the page's token (the session cookie has to work
  inside Canvas's frame), and the tests send every change without it to
  check that it's refused. Students only ever reach their own records.
* Grades and official notes' text are never stored; medical note types
  are never read, whatever Settings maps them to.
* A strict Content Security Policy (no inline scripts), no page is kept
  by the browser, and downloads can't carry spreadsheet formulas.
* Calendar links are kept only as a hash, pause after 60 days without a
  visit, and are turned off when someone hands over their work or leaves.
* Google access uses no key file. Email goes out from a separate job
  account; the web app's delegation is limited to calendar events and,
  when those features are on, Drive file details and the staff directory.

* Builds install exact, checked packages: Python with hashes, the new look
  from its lock file, GitHub Actions pinned by commit, with Dependabot
  proposing updates as pull requests.

Each school runs and secures its own copy: keep Canvas developer keys,
Secret Manager secrets and `deploy/env.yaml` private, deploy releases
promptly, and limit who can change Settings.
[docs/REPO-SECURITY.md](docs/REPO-SECURITY.md) is a checklist for the GitHub
and Google Cloud settings that keep the code itself safe: who can put code
into production, protecting `main` and release tags, accounts, and GitHub's
free security features.
