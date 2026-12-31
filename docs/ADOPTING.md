# Adopting Insights at your school

Insights is free and MIT-licensed, and each school runs its own copy in its
own Google Cloud project. This page is the whole path, in the order to take
it. The technical part is an afternoon for whoever looks after your Google
Cloud; the rest is choosing, inside Insights, what your school wants on.

## Before you start (a week ahead)

- **Look first.** The [screenshot tour](https://downtown-school-seattle.github.io/canvas-insights/),
  the [demo in Codespaces](DEMO.md), or a [public demo you host](DEMO.md#host-a-public-demo-for-your-school)
  for colleagues to click around in.
- **Who does what.** One person with a Canvas admin role (to add the LTI
  keys), one with Google Cloud owner access (to run the setup script), and,
  for the optional parts, someone who can change Google Workspace's
  domain-wide delegation and your student information system's API access.
- **What it costs.** A school's copy runs on Cloud Run and Firestore; small
  and mid-size schools usually sit within or near Google Cloud's free tier.
  Billing has to be on in the project either way.
- **Support.** Insights is shared as is: maintainers fix what they can when
  they can ([Support](../README.md#support)). Your copy keeps working without
  them, and the code is yours to change.

## The afternoon (Google Cloud and Canvas)

1. **Make a Google Cloud project** with billing on, and open Cloud Shell in it.
2. **Run the setup script**:
   `git clone https://github.com/downtown-school-seattle/canvas-insights && cd canvas-insights && python3 scripts/setup.py`.
   It asks a few questions (the project, a region, your Canvas address), makes
   the database, the secrets and the service, and deploys. If it stops, fix
   what it says and run it again: it picks up where it left off.
   ([SETUP.md](SETUP.md#the-quick-way-the-setup-script) has every step.)
3. **Add the Canvas keys.** The script prints the two developer keys to make
   in Canvas (Admin → Developer Keys: an LTI key and an API key), then
   `python3 scripts/setup.py canvas` finishes with their IDs. Install the app
   in your Canvas account.
4. **Open Insights from Canvas** as an admin. The **setup check** (Settings)
   says what's working and what to fix, in plain words.

## The first week (inside Insights)

5. **Getting started** (Home shows it to Insights admins) walks through your
   school's choices: its name, logo and colours, who the admins are, which
   parts are on, departments, and who handles what.
6. **Your student information system** (optional): Blackbaud
   ([BLACKBAUD.md](BLACKBAUD.md)) or Veracross ([VERACROSS.md](VERACROSS.md)),
   for class lists, advisors and the accounts work.
7. **Accounts** (optional): Google Workspace, JumpCloud, signatures, class
   drives, school calendars and door access in Account changes; new students
   from Ravenna. Each needs a permission named on its own Setup.
8. **Tell people.** The [how-to guides](guides/README.md) are written to paste
   into a handbook, one per role.

## Keeping it up to date

- `python3 scripts/setup.py autodeploy` deploys each new release (or each
  change on your own branch) by itself; `python3 scripts/setup.py update`
  does it by hand. Read the [changelog](../CHANGELOG.md) for any step a
  release needs in Canvas or Google.
- To change Insights for your school, fork the repository and point
  autodeploy at your fork. Keep school choices in Settings or your school
  profile, not in code, so updates merge cleanly
  ([CONTRIBUTING.md](../CONTRIBUTING.md)).

## Giving back

Found a bug or built something other schools would use? Open an issue or a
pull request. A short note on how your school uses Insights helps the next
school decide.
