# Setting up Insights

For the person who sets up and looks after your school's copy of Insights.
How each part works, and the choices your school makes, are in
[FEATURES.md](FEATURES.md); short guides for students and staff are in
[guides](guides/README.md).

You need:

- A Google Cloud project with billing turned on. A small school typically
  stays within or near Cloud Run's free tier.
- A Canvas admin, for about 15 minutes.
- About 30 minutes with the setup script, or an afternoon by hand.

**Contents**

- [The quick way: the setup script](#the-quick-way-the-setup-script)
- [By hand](#by-hand): steps 1 to 7
- [Nightly job](#nightly-job-reminders-clean-up-and-dashboards)
- [Optional extras](#optional-extras): calendar invites, backups and alerts,
  Blackbaud
- [Setup check](#setup-check)
- [Your school's choices](#your-schools-choices)
- [Updating](#updating)
- [Troubleshooting](#troubleshooting)

## The quick way: the setup script

1. Click **Open in Cloud Shell** in the [README](../README.md#setting-it-up).
   Google Cloud Shell opens in your browser with this repository and a
   step-by-step guide beside it ([tutorial.md](tutorial.md)). Nothing is
   installed on your computer. (Or, in any Cloud Shell:
   `git clone https://github.com/downtown-school-seattle/canvas-insights && cd canvas-insights`.)
2. Run:

   ```
   python3 scripts/setup.py
   ```

   It asks for your project, region, Canvas address and time zone, then does
   steps 1 to 5 below and the nightly job: it turns on the Google services,
   creates the Firestore database, the service accounts and the secrets,
   writes `deploy/env.yaml`, and deploys. Every command is printed before it
   runs.
3. Partway through, it prints exactly what a Canvas admin creates (the two
   developer keys, with your addresses and the scopes filled in), then asks
   for the two client IDs and the API key's secret. Not ready? Leave the first
   question blank and run `python3 scripts/setup.py canvas` later.
4. Finish with [step 6](#6-install-it-in-canvas) (install it in Canvas) and
   the [setup check](#setup-check).

If anything fails, fix what it says and run the script again: it skips what's
already done. `python3 scripts/setup.py --dry-run` prints the commands
without running them. Keep the folder it ran in: `deploy/env.yaml` there
holds your deployment's settings (Cloud Shell keeps your home folder).

## By hand

The same steps, one at a time. The order matters a little: Canvas needs the
tool's address, and the tool needs the IDs Canvas gives you. So pick the
address first, create the Canvas keys, then deploy. (The setup script
deploys first with placeholder IDs and fills them in after; either works.)

### 1. Pick the tool's address

Either works:

- **The Cloud Run address** (simplest). It's predictable before you deploy:
  `https://SERVICE-PROJECT_NUMBER.REGION.run.app`. With the commands below:
  `https://canvas-insights-PROJECT_NUMBER.us-west1.run.app`. Find your project
  number with `gcloud projects describe PROJECT --format='value(projectNumber)'`.
- **Your own subdomain**, such as `https://insights.yourschool.org`. Cloud Run
  [domain mapping](https://docs.cloud.google.com/run/docs/mapping-custom-domains)
  supports `us-west1` but is still in Preview; Google recommends a load
  balancer or Firebase Hosting for production.

If the address changes later, update both Canvas keys and `TOOL_BASE_URL`.

Below, `TOOL` means that address, with no trailing slash.

### 2. Create the two Canvas developer keys

A Canvas admin does this in **Admin → (root account) → Developer Keys**.

#### API key (lets the tool read Canvas as the teacher)

1. **+ Developer Key → + API Key.**
2. **Key Name:** Insights. **Owner Email:** whoever maintains the tool.
3. **Redirect URIs:** `TOOL/oauth/callback`
4. **Enforce Scopes** (recommended): turn it on, and select the scopes below.
   `deploy/env.example.yaml` lists the same ones under `API_SCOPES`; a test
   keeps both lists in step with the Canvas calls Insights makes.

   Course views (every teacher):
   - `url:GET|/api/v1/courses/:id`
   - `url:GET|/api/v1/courses/:course_id/sections`
   - `url:GET|/api/v1/courses/:course_id/enrollments`
   - `url:GET|/api/v1/courses/:course_id/assignments`
   - `url:GET|/api/v1/courses/:course_id/students/submissions`
   - `url:GET|/api/v1/courses/:course_id/assignment_groups`
   - `url:GET|/api/v1/courses/:course_id/grading_periods`

   What's expected (an assignment's description, to match the school's
   instruction words, and the course's teachers, to send students' questions to):
   - `url:GET|/api/v1/courses/:course_id/assignments/:id`
   - `url:GET|/api/v1/courses/:course_id/users`

   Differentiation tags (reading them; leave out to skip tags):
   - `url:GET|/api/v1/courses/:course_id/group_categories`
   - `url:GET|/api/v1/courses/:course_id/groups`
   - `url:GET|/api/v1/group_categories/:group_category_id/groups`
   - `url:GET|/api/v1/groups/:group_id/users`

   Student support, Scope & sequence and the 4-year planner (lists courses
   and people; earlier years of a course; its modules; and the pages whose
   links to Google documents Scope & sequence collects; and for Canvas tools,
   removing a teacher's access section and deleting empty courses):
   - `url:GET|/api/v1/accounts/:account_id/courses`
   - `url:GET|/api/v1/accounts/:account_id/users`
   - `url:GET|/api/v1/courses`
   - `url:GET|/api/v1/users/:user_id/courses`
   - `url:GET|/api/v1/users/:user_id/profile`
   - `url:GET|/api/v1/courses/:course_id/modules`
   - `url:GET|/api/v1/courses/:course_id/modules/:module_id/items`
   - `url:GET|/api/v1/courses/:course_id/pages`
   - `url:DELETE|/api/v1/sections/:id`
   - `url:DELETE|/api/v1/courses/:id`

   Requests, work recovery and messages (the only ones that change Canvas
   besides tags): Canvas inbox messages, new due dates for an approved
   absence, and excusing work in a recovery plan:
   - `url:POST|/api/v1/conversations`
   - `url:POST|/api/v1/courses/:course_id/assignments/:assignment_id/overrides`
   - `url:PUT|/api/v1/courses/:course_id/assignments/:assignment_id/submissions/:user_id`
   - `url:GET|/api/v1/courses/:course_id/settings` (the course's default due
     time, so new due dates match Canvas's; without it they're 11:59 PM)

   Academic support times on the student's Canvas Calendar (check-ins, office
   hours, tutoring):
   - `url:POST|/api/v1/calendar_events`
   - `url:DELETE|/api/v1/calendar_events/:id`

   Managing differentiation tags from Student support (leave out to keep tags
   read-only in Insights):
   - `url:POST|/api/v1/courses/:course_id/group_categories`
   - `url:POST|/api/v1/group_categories/:group_category_id/groups`
   - `url:POST|/api/v1/groups/:group_id/memberships`
   - `url:DELETE|/api/v1/groups/:group_id/users/:user_id`
   - `url:PUT|/api/v1/groups/:group_id`
   - `url:DELETE|/api/v1/groups/:group_id`
   - `url:PUT|/api/v1/group_categories/:group_category_id`
   - `url:DELETE|/api/v1/group_categories/:group_category_id`

   Courses & rosters (optional; Blackbaud → Setup lists any that are missing):
   creating courses, sections and Canvas accounts from Blackbaud's classes,
   adding students and teachers, making an enrollment inactive or switching it
   back on, renaming what Insights created, and making next year's terms from
   Blackbaud's. Made as the person who applies them, who needs a Canvas admin
   role (and, for terms, Canvas's permission to manage them):
   - `url:GET|/api/v1/accounts/:account_id/terms`
   - `url:POST|/api/v1/accounts/:account_id/terms`
   - `url:POST|/api/v1/accounts/:account_id/courses`
   - `url:POST|/api/v1/courses/:course_id/sections`
   - `url:POST|/api/v1/sections/:section_id/enrollments`
   - `url:PUT|/api/v1/courses/:course_id/enrollments/:id/reactivate`
   - `url:DELETE|/api/v1/courses/:course_id/enrollments/:id`
   - `url:PUT|/api/v1/courses/:id`
   - `url:PUT|/api/v1/sections/:id`
   - `url:POST|/api/v1/accounts/:account_id/users`

   Courses & rosters' blueprints and copying last year's course (optional):
   - `url:GET|/api/v1/courses/:course_id/blueprint_templates/:template_id/associated_courses`
   - `url:PUT|/api/v1/courses/:course_id/blueprint_templates/:template_id/update_associations`
   - `url:POST|/api/v1/courses/:course_id/blueprint_templates/:template_id/migrations`
   - `url:POST|/api/v1/courses/:course_id/content_migrations`
   - `url:GET|/api/v1/courses/:course_id/content_migrations/:id`

   After updating Insights, check the changelog for new scopes: a call Canvas
   doesn't allow fails for that one feature.

   Also check **Allow Include Parameters**: the tool asks for submission
   comments, rubric assessments and section due dates, which are include
   parameters.
5. **Save**, then switch the key **ON**.
6. Note the **client ID** (the number in the Details column) and the
   **secret** (Details → Show Key).

#### LTI key (puts Insights in course navigation and "Insights" in the left-hand menu)

1. **+ Developer Key → + LTI Key.**
2. **Key Name:** Insights. **Redirect URIs:** `TOOL/lti/launch`
3. **Method:** either
   - **Enter URL**, with `TOOL/lti/config.json`, once Insights is deployed
     (add `?default=disabled` for a course tab that starts hidden, so each
     teacher turns it on in Course Settings → Navigation; add `&new_tab=1`,
     or `?new_tab=1`, to open Insights in its own browser tab); or
   - **Paste JSON**, before it's deployed: run
     `python scripts/canvas_config.py TOOL` (with `--hidden` or `--new-tab`)
     in a copy of the repository with the requirements installed
     (`pip install -r requirements.txt`), and paste what it prints.
4. (The custom fields in that configuration matter: if you ever change the
   key, keep them.)

   The configuration puts Insights in five places in Canvas: the course
   menu (teachers only), the left-hand menu (twice: **Insights** for
   everyone, and **Admin tools**, which Canvas shows only to people with an
   account admin role and Insights opens only for its own admins), and two for **AI use
   disclosures**: the bottom of each assignment, quiz and discussion page
   (`assignment_view`, for everyone in the course; it shrinks to nothing on
   pages that don't ask for a disclosure) and the bottom of their Edit pages
   (`assignment_edit`, where teachers switch it on). A key set up before
   these were added: open it (**Edit**) and **Save** so Canvas reads the
   configuration again (with **Paste JSON**, paste the new output first).
   To leave AI use disclosures out, switch them off in Settings → Getting started and admins: the spaces then stay empty.
5. **Save**, then switch the key **ON**.
6. Note its **client ID**.

### 3. Create the secrets and the database

Generate the tool's signing key and a session secret, and store them, with
the API key's secret, in Secret Manager (`python scripts/generate_secrets.py`
does the first two, if you've installed the requirements):

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com --project PROJECT

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out tool-private-key.pem
python3 -c "import secrets; print(secrets.token_urlsafe(48), end='')" \
  | gcloud secrets create insights-session-secret --data-file=-
gcloud secrets create insights-tool-key --data-file=tool-private-key.pem
printf '%s' 'THE_API_KEY_SECRET' | gcloud secrets create insights-api-secret --data-file=-
rm tool-private-key.pem
```

Give the tool its own service account that can read only those secrets:

```
gcloud iam service-accounts create canvas-insights --display-name "Insights for Canvas"
for s in insights-session-secret insights-tool-key insights-api-secret; do
  gcloud secrets add-iam-policy-binding $s \
    --member "serviceAccount:canvas-insights@PROJECT.iam.gserviceaccount.com" \
    --role roles/secretmanager.secretAccessor
done
```

#### Storage: Firestore

Insights keeps what it needs (requests, plans, settings and so on) in
Firestore, in Native mode, in the same Google Cloud project. There's no
server to run. Turn on daily backups too (see
[Backups and alerts](#backups-and-alerts)): Firestore doesn't keep any by
default.

If the project already has a default database in **Datastore mode** (check
with `gcloud firestore databases describe --database='(default)'
--format='value(type)'`), leave it alone and give Insights its own Native
mode database: `gcloud firestore databases create --database=insights
--location=us-west1 --type=firestore-native`, then set
`FIRESTORE_DATABASE: "insights"` in `deploy/env.yaml` and use
`--database=insights` in the backup command.

```
gcloud services enable firestore.googleapis.com --project PROJECT
gcloud firestore databases list --project PROJECT   # is there a (default) database?
gcloud firestore databases create --location=REGION --project PROJECT   # if not
gcloud projects add-iam-policy-binding PROJECT \
  --member=serviceAccount:canvas-insights@PROJECT.iam.gserviceaccount.com --role=roles/datastore.user
```

### 4. Fill in the settings

```
cp deploy/env.example.yaml deploy/env.yaml
```

Edit `deploy/env.yaml`: `TOOL_BASE_URL`, `CANVAS_BASE_URL` (your Canvas
address) and the two client IDs. If you didn't enforce scopes on the API key,
delete the `API_SCOPES` entry. The `SCHOOL_SETTINGS` block is optional:
your school's choices are easier to set on Insights' Settings page once it's
running (see [Your school's choices](#your-schools-choices)).
`deploy/env.yaml` is kept out of git; keep a copy somewhere safe.

If your Canvas is self-hosted or you're testing on Instructure's beta or test
environment, also set `LTI_ISSUER`, `LTI_AUTH_ENDPOINT` and
`LTI_PLATFORM_JWKS_URL` (see `insights/config.py`).

### 5. Deploy

Cloud Run builds the code with Cloud Build. In newer projects, Cloud Build
runs as the Compute Engine default service account, which may start with no
permissions. Give it the Cloud Run Builder role once:

```
BUILD_SA=$(gcloud builds get-default-service-account --format='value(serviceAccountEmail)' | sed 's|.*/||')
gcloud projects add-iam-policy-binding PROJECT \
  --member="serviceAccount:$BUILD_SA" --role=roles/run.builder --condition=None
```

Wait a minute for it to apply, then, from the repository folder:

```
gcloud run deploy canvas-insights \
  --source . \
  --region us-west1 \
  --allow-unauthenticated \
  --service-account canvas-insights@PROJECT.iam.gserviceaccount.com \
  --env-vars-file deploy/env.yaml \
  --set-secrets SESSION_SECRET=insights-session-secret:latest,TOOL_PRIVATE_KEY=insights-tool-key:latest,API_CLIENT_SECRET=insights-api-secret:latest
```

`--allow-unauthenticated` is required because Canvas and teachers' browsers
reach the tool directly. Every page that shows data still requires a verified
Canvas launch.

Check it's up: `TOOL/health` should return `{"ok": true}`, and
`TOOL/lti/jwks` should show one public key.

Cloud Run scales to zero when no one is using it, so a school this size
typically stays within or near the free tier.

### 6. Install it in Canvas

For a pilot, install it in one sub-account or a few courses rather than the
whole school:

1. In the sub-account (or course): **Settings → Apps → View App
   Configurations → + App**.
2. **Configuration Type:** By Client ID. Paste the **LTI key's** client ID.
   **Submit**, then **Install**.
3. Optional: to accept launches only from this installation, open the app's
   gear menu → **Deployment Id**, and put that value in `LTI_DEPLOYMENT_IDS`
   in `deploy/env.yaml`. Redeploy.

### 7. Try it

1. As a Canvas admin, open **Insights** from Canvas's left-hand menu. The
   first time, Canvas asks you to authorize Insights: choose **Authorize**.
   Insights opens on Home.
2. Go to **Settings → Getting started and admins** and choose **Run the setup check**
   (see [Setup check](#setup-check)). Fix anything it flags.
3. On the same page, name the **Insights admins**, set your school's name and
   time zone, and switch off any part you won't use. Then work through each
   area's settings ([FEATURES.md](FEATURES.md) explains each part).
4. As a teacher, open a course: **Insights** appears in course navigation and
   shows that course's students, grading and missing work.

## Nightly job: reminders, clean-up and dashboards

The setup script deploys and schedules this job for you; the summary email
and BigQuery dashboards still need the extra steps below. By hand, use the
commands below.

One Cloud Run job, run once a day from the same code, does three things.
Each is skipped until it's set up, and one failing doesn't stop the others.

* **The summary email:** one email to each teacher or advisor listing
  everything waiting on them across Insights (absences to approve, tests
  that need a time, work recovery parts, input on academic support plans,
  letter requests, advisees' 4-year plans). It's sent on a weekday only when
  something is new or due within two days, plus a roundup on Mondays, from
  `REMINDER_SENDER` (or the calendar organizer) through Gmail. Each person
  can choose weekly or none at the bottom of their Home page; admins can turn
  it off for everyone under Settings → Messages and links → Messages and emails.
  It never goes to students.
* **Clean-up:** absences and bookings are deleted the number of days after
  they're over set on the Settings page ("How long requests are kept").
  0, the default, keeps them.
* **Dashboards:** with `BIGQUERY_DATASET` set, the requests are copied each
  night into `requests_absences`, `requests_absence_courses` and
  `requests_bookings` in that dataset (replaced each time), for dashboards
  like the ones built on the old forms. Students' email addresses aren't
  copied.

**It runs as its own service account, and only it can send email.**
Domain-wide delegation for Gmail lets the account that holds it send mail
as *anyone* in the school's Google Workspace, so it goes on a separate
account that nothing on the internet runs as, and the web app keeps only
the calendar scope. The job also runs without the app's secrets (it never
signs anyone in).

```
# The job's own service account
gcloud iam service-accounts create insights-nightly --display-name "Insights nightly job" --project PROJECT
JOB_SA=insights-nightly@PROJECT.iam.gserviceaccount.com
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:$JOB_SA --role=roles/datastore.user
gcloud iam service-accounts add-iam-policy-binding $JOB_SA \
  --member=serviceAccount:$JOB_SA --role=roles/iam.serviceAccountTokenCreator --project PROJECT
gcloud iam service-accounts describe $JOB_SA --format='value(uniqueId)'   # for the Admin console
gcloud services enable gmail.googleapis.com cloudscheduler.googleapis.com --project PROJECT

# Dashboards (optional): the dataset, and permission to load it
bq --project_id PROJECT mk --dataset --location=US PROJECT:insights
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:$JOB_SA --role=roles/bigquery.jobUser
bq add-iam-policy-binding --member=serviceAccount:$JOB_SA --role=roles/bigquery.dataEditor PROJECT:insights

# Add to deploy/env.yaml (both optional):
#   BIGQUERY_DATASET: "insights"
#   REMINDER_SENDER: "forms@school.org"

# The job (run this again after each update, like the service). No secrets.
gcloud run jobs deploy insights-nightly --source . --region us-west1 --project PROJECT \
  --service-account $JOB_SA --env-vars-file deploy/env.yaml \
  --command python --args=-m,insights.jobs --max-retries 1 --task-timeout 15m

# Run it every school-day morning at 6:40 (Pacific)
gcloud run jobs add-iam-policy-binding insights-nightly --region us-west1 --project PROJECT \
  --member=serviceAccount:$JOB_SA --role=roles/run.invoker
gcloud scheduler jobs create http insights-nightly --location us-west1 --project PROJECT \
  --schedule "40 6 * * 1-5" --time-zone "America/Los_Angeles" --http-method POST \
  --uri "https://run.googleapis.com/v2/projects/PROJECT/locations/us-west1/jobs/insights-nightly:run" \
  --oauth-service-account-email $JOB_SA

# Try it now
gcloud run jobs execute insights-nightly --region us-west1 --project PROJECT --wait
```

**Emails to teachers right away.** When a teacher, advisor or counselor
needs to do something (approve an absence, fill in a recovery plan, write a
letter...), Insights emails them from the same sender, through the same
Gmail delegation. The web app doesn't get that delegation: it leaves the
email in Firestore and starts a second, small job, `insights-notices`,
which sends it within a minute or so (the nightly job also sends anything
left waiting). It only needs the app to be allowed to start it.
`python3 scripts/setup.py notices` does this for you; by hand:

```
IMAGE=$(gcloud run jobs describe insights-nightly --region us-west1 --project PROJECT \
  --format='value(spec.template.spec.template.spec.containers[0].image)')
gcloud run jobs deploy insights-notices --image $IMAGE --region us-west1 --project PROJECT \
  --service-account $JOB_SA --env-vars-file deploy/env.yaml \
  --command python --args=-m,insights.jobs,notices --max-retries 1 --task-timeout 5m
gcloud run jobs add-iam-policy-binding insights-notices --region us-west1 --project PROJECT \
  --member=serviceAccount:canvas-insights@PROJECT.iam.gserviceaccount.com --role=roles/run.invoker
```

Insights only knows the address of someone who has opened it, so anyone
who hasn't yet (and everyone, until this job is set up) gets a Canvas
message instead. Students always get Canvas messages. Settings → Getting started and admins → Run the setup check shows whether emails are going out.

Then in the Google Admin console (super admin): **Security → Access and data
control → API controls → Manage domain-wide delegation → Add new**, with the
job account's `uniqueId` and only the scope
`https://www.googleapis.com/auth/gmail.send`. Keep the web app's entry to
`https://www.googleapis.com/auth/calendar.events` alone.

Keep the list of people with roles on the Google Cloud project short: anyone
who can deploy code or act as these service accounts could use the
delegation.

## The accounts job

[Account changes](FEATURES.md#account-changes), [New students from
Ravenna](FEATURES.md#new-students-from-ravenna) and the [Data
retention](FEATURES.md#data-retention) check each run once a night in a
third job, `insights-accounts`, if the school wants them to. Unlike the
nightly job, it reads Blackbaud (and uses the sealed JumpCloud and Ravenna
keys), so it runs as Insights' own service account with the same settings
and secrets as the web app. Nothing it does changes an account unless an
admin has switched that kind of change on in Account changes → Setup; with
nothing switched on it only checks and tells the admins what's waiting.

```
IMAGE=$(gcloud run services describe canvas-insights --region us-west1 --project PROJECT \
  --format='value(spec.template.spec.containers[0].image)')
# The same --set-secrets as the web app (gcloud run services describe canvas-insights shows them),
# including Blackbaud's if it's connected.
gcloud run jobs deploy insights-accounts --image $IMAGE --region us-west1 --project PROJECT \
  --service-account canvas-insights@PROJECT.iam.gserviceaccount.com --env-vars-file deploy/env.yaml \
  --set-secrets SESSION_SECRET=insights-session-secret:latest,TOOL_PRIVATE_KEY=insights-tool-key:latest,API_CLIENT_SECRET=insights-api-secret:latest \
  --command python --args=-m,insights.jobs,accounts --max-retries 0 --task-timeout 20m
gcloud run jobs add-iam-policy-binding insights-accounts --region us-west1 --project PROJECT \
  --member=serviceAccount:$JOB_SA --role=roles/run.invoker
gcloud scheduler jobs create http insights-accounts --location us-west1 --project PROJECT \
  --schedule "15 5 * * *" --time-zone "America/Los_Angeles" --http-method POST \
  --uri "https://run.googleapis.com/v2/projects/PROJECT/locations/us-west1/jobs/insights-accounts:run" \
  --oauth-service-account-email $JOB_SA
```

Google Workspace: Account changes acts as the Workspace admin named on its
page, through the same domain-wide delegation entry as the accounts check.
Add these scopes to that entry (Google Admin → Security → Access and data
control → API controls → Manage domain-wide delegation):

* `https://www.googleapis.com/auth/admin.directory.user.readonly` (already there for the accounts check)
* `https://www.googleapis.com/auth/admin.directory.user` (making, suspending and moving accounts)
* `https://www.googleapis.com/auth/admin.directory.group.member` (adding and removing group members)
* `https://www.googleapis.com/auth/admin.datatransfer` (Data retention, and Account changes' leavers' Drive handover: handing on a former account's Drive files)
* `https://www.googleapis.com/auth/gmail.settings.basic` (Account changes: signatures designed on Admin → Email signatures, set as each person on every address they send as)
* `https://www.googleapis.com/auth/calendar` (Account changes: school calendars in each person's list)
* `https://www.googleapis.com/auth/drive` (Account changes: class shared drives)

Add only the ones for parts you switch on. Door access in UniFi Access needs no
Google permission; it needs an address Insights can reach the console's API at
(port 12445; a Cloudflare Tunnel from a machine on the school's network is the
usual way) and an API token from UniFi Access (Settings → General → Advanced →
API Token) that can view and edit users.

JumpCloud (if your staff accounts start there, as they do at schools that
use JumpCloud's Google Workspace integration): in JumpCloud, **Settings →
Service Accounts → New**, give it a role that can create and suspend users,
and choose an API key. Paste the key on **Account changes → Setup**, switch
on **Staff accounts start in JumpCloud**, and name the user group that's
bound to your Google Workspace directory under **JumpCloud groups for new
staff**: new staff are put in it, and JumpCloud makes their Google account.
A service account belongs to the school rather than to a person, so the key
keeps working when someone leaves. With JumpCloud on, Insights never makes
staff's Google accounts and never suspends them in Google: suspending a
leaver in JumpCloud suspends their Google account too. The setup check tests
the key and says if no group is named.

Each part asks Google only for the scope it needs. The job records each run
for the setup check (`app_meta/accounts_job`), and exits non-zero if a part
failed, so the alert in [Backups and alerts](#backups-and-alerts) notices.

## The class calendars job

[Class calendars](guides/admins-class-calendars.md) keep everyone's classes from
Blackbaud in their Google Calendar. The `insights-calendars` job does it,
at 2:15am each night, or each Monday if you choose weekly (every calendar,
putting in what changed and back what was deleted or edited by hand). Like the accounts job it reads Blackbaud, so it
runs as the web app's service account with the app's settings and secrets.

```
python3 scripts/setup.py calendars
```

That deploys the job from the app's image with the app's secrets, asks how
many tasks to split the work across (one is plenty for a few hundred people;
each works many calendars at once, and the first reads Blackbaud once and
shares it), asks nightly or weekly, lets the nightly job's account start it on its schedule and
the app start it when an admin asks, and turns on the Calendar API. Merges
redeploy it along with the app.

It acts as each person through the web app's domain-wide delegation entry,
which needs `https://www.googleapis.com/auth/calendar.events` (already there
if calendar invites are set up). For the school's own colours (a colour rule
with its own hex, added to each calendar as a custom event label), add
`https://www.googleapis.com/auth/calendar.calendars` to the same entry too:
adding a label changes the calendar's settings, which `calendar.events`
doesn't allow. Without it, events use the nearest of Google's eleven colours.
Nothing happens until an admin switches it on in Admin → Class calendars.

## The sign-in job

[Sign-in](guides/staff-sign-in.md) compares Blackbaud's expected students
with Sign In App's sign-ins each school day. The `insights-signin` job works
the day out at the time you choose (9:30 by default), posts the summary to
the Slack channel set on Records → Sign-in, tells the people named for
Sign-in about students not signing in regularly, and looks again at 6:30pm.
It reads Blackbaud's attendance, so it runs as the web app's service account
with the app's settings and secrets.

```
python3 scripts/setup.py signin
```

Sign In App's API key and secret are pasted on Records → Sign-in → Setup,
where they're sealed before they're stored.

## The tasks job

Long work people start in Insights, such as building next year's schedule,
runs in the `insights-tasks` job, on the server, so nobody has to keep a page
open. **Running now**, next to the bell in Insights' top bar, shows how far
each task has got, and whoever started one gets a notification when it's
done. Insights starts the job when someone starts such work; it has no
schedule. It runs as the web app's service account with the app's settings
and secrets (2 CPUs and 2 GiB, for the schedule solver).

```
python3 scripts/setup.py tasks
```

Until it's set up, builds run while the page waits, for up to 90 seconds;
with it, for up to 10 minutes. Course copies (done by Canvas) and Drive
handovers (done by Google) show in Running now either way.

## Optional extras

### Blackbaud

To check Canvas's courses and class lists against Blackbaud Education
Management and record planned absences in its attendance, follow
**Blackbaud → Setup** in Insights, or [BLACKBAUD.md](BLACKBAUD.md). The keys
are entered with `python3 scripts/setup.py blackbaud`.

### Docket

Team tasks and projects for faculty and staff, with a database of its own:
`python3 scripts/setup.py docket`. See [DOCKET.md](DOCKET.md).

### A public address

The catalog's link for families, calendar links and the logo in emails can
use a school address (`https://insights.yourschool.org`) instead of Cloud
Run's, through a small Cloudflare Worker that passes on only those pages:
`python3 scripts/setup.py public`. See [PUBLIC-ADDRESS.md](PUBLIC-ADDRESS.md).

### Calendar invites

A service account can't invite people to calendar events on its own, so
Insights acts as one Google Workspace account (the *calendar organizer*)
that can edit the accommodations calendar.

1. Let the service account sign its own sign-ins (no key files):
   ```
   gcloud services enable iamcredentials.googleapis.com calendar-json.googleapis.com --project PROJECT
   gcloud iam service-accounts add-iam-policy-binding canvas-insights@PROJECT.iam.gserviceaccount.com \
     --member=serviceAccount:canvas-insights@PROJECT.iam.gserviceaccount.com --role=roles/iam.serviceAccountTokenCreator --project PROJECT
   gcloud iam service-accounts describe canvas-insights@PROJECT.iam.gserviceaccount.com --format='value(uniqueId)'
   ```
2. In the Google Admin console (super admin): **Security → Access and data
   control → API controls → Manage domain-wide delegation → Add new**. Client
   ID: the `uniqueId` from above. Scope:
   `https://www.googleapis.com/auth/calendar.events`.
3. Set `ACCOMMODATIONS_CALENDAR_ID` (Calendar settings → Integrate calendar
   → Calendar ID) and `CALENDAR_ORGANIZER` (an account with "Make changes to
   events" on that calendar) in `deploy/env.yaml`.

Without these two settings, requests still work; there are just no invites.

Canvas doesn't let students read teachers' email addresses, so Insights
remembers each person's email when they open it from Canvas. A teacher who
has never opened Insights isn't on calendar invites yet; they get a Canvas
inbox message about the booking instead.

### Drive titles

Scope & sequence collects the links to Google Docs, Slides, Sheets, Forms
and Drive folders in each course's Canvas modules, assignments, pages and
syllabus, so teachers can attach them to units. Without anything more,
each link shows the words Canvas has for it. With Drive titles on, Insights
also reads each document's details in Drive: its real title and type, when
it last changed, who can open it (anyone with the link, anyone at the
school, or only the people it's shared with), and what's in a linked folder.
It never reads a document's contents.

Insights asks Drive *as the teacher who's looking*, so they only ever see
titles they could already see in Drive. That uses domain-wide delegation,
like calendar invites, with Drive's read-only *metadata* scope.

1. Do step 1 of [Calendar invites](#calendar-invites) if you haven't (the
   service account signs its own sign-ins), and turn on the Drive API:
   ```
   gcloud services enable drive.googleapis.com --project PROJECT
   ```
2. In the Google Admin console (super admin): **Security → Access and data
   control → API controls → Manage domain-wide delegation**. Edit the web
   app's entry (the `uniqueId` of `canvas-insights@PROJECT`), or add it, and
   add the scope `https://www.googleapis.com/auth/drive.metadata.readonly`
   (scopes are separated by commas; keep `calendar.events` if it's there).
3. Set `GOOGLE_DRIVE_TITLES: "on"` in `deploy/env.yaml` and deploy.

What this allows: the web app's service account can read the *names*,
types, sharing and folder listings of files in anyone's Drive at the school,
though Insights only ever asks about documents linked from a teacher's own
Canvas course, as that teacher. As with the other delegations, keep the list
of people who can deploy or act as the service account short. To stop it,
remove the scope in the Admin console and set `GOOGLE_DRIVE_TITLES` back to
empty.

Insights keeps a copy of what it read for a day (Firestore collection
`cmap_drive`, per person and document), so the panel opens quickly.

### Backups and alerts

Daily Firestore backups, kept two weeks (restoring makes a new database; see
`gcloud firestore databases restore --help`):

```
gcloud firestore backups schedules create --database='(default)' \
  --recurrence=daily --retention=14d --project PROJECT
```

An email when something breaks: the nightly job fails, or the app returns
server errors (which is what a failed calendar invite or Canvas outage looks
like).

```
gcloud services enable monitoring.googleapis.com --project PROJECT
gcloud beta monitoring channels create --display-name "Insights admin" \
  --type email --channel-labels email_address=you@school.org --project PROJECT
gcloud beta monitoring channels list --project PROJECT --format='value(name)'   # copy the channel name

gcloud logging metrics create insights_errors --project PROJECT \
  --description "Insights server errors and nightly job failures" \
  --log-filter 'resource.labels.service_name="canvas-insights" AND httpRequest.status>=500
OR (resource.type="cloud_run_job" AND resource.labels.job_name="insights-nightly" AND severity>=ERROR)'

cat > /tmp/insights-alert.json <<'JSON'
{"displayName": "Insights errors", "combiner": "OR",
 "conditions": [
  {"displayName": "Server errors",
   "conditionThreshold": {"filter": "metric.type=\"logging.googleapis.com/user/insights_errors\" AND resource.type=\"cloud_run_revision\"",
     "comparison": "COMPARISON_GT", "thresholdValue": 2, "duration": "0s",
     "aggregations": [{"alignmentPeriod": "3600s", "perSeriesAligner": "ALIGN_SUM", "crossSeriesReducer": "REDUCE_SUM"}]}},
  {"displayName": "Nightly job failed",
   "conditionThreshold": {"filter": "metric.type=\"logging.googleapis.com/user/insights_errors\" AND resource.type=\"cloud_run_job\"",
     "comparison": "COMPARISON_GT", "thresholdValue": 0, "duration": "0s",
     "aggregations": [{"alignmentPeriod": "3600s", "perSeriesAligner": "ALIGN_SUM", "crossSeriesReducer": "REDUCE_SUM"}]}}],
 "alertStrategy": {"autoClose": "86400s"}}
JSON
gcloud alpha monitoring policies create --policy-from-file /tmp/insights-alert.json \
  --notification-channels CHANNEL_NAME --project PROJECT
```

That alerts on more than two server errors in an hour (so one stray failure
doesn't email anyone), or on any error from the nightly job.

## Setup check

**Settings → Getting started and admins → Run the setup check** checks this copy of
Insights and says how to fix anything that isn't right: the version, storage
(Firestore), your Canvas sign-in, every Canvas API scope Insights reads with
(tested live on one course), whether Copy link knows Insights' Canvas link,
calendar invites and the summary email (both optional), when the nightly job
last ran, Blackbaud or Veracross, Slack, the accounts check's Google access,
Docket's database, and school choices kept only in the deployment. Parts a
school doesn't use say "skip" with where to start. It never changes
Canvas, so scopes that would (messages, new due dates, excusing work,
managing tags) are listed but not tried. Run it as a Canvas admin after
setting up and after each update.

## Before the first real day

A short list for the week before teachers and students use Insights for real:

1. **Setup check, as a Canvas admin:** every line ok or skip. A "fail" says what to fix.
2. **Getting started** (Settings → Getting started and admins) all ticked: school name, year, colors, who the admins are.
3. **The nightly and notices jobs** have run once (Setup check shows when), so summary emails and
   reminders go out.
4. **Try it as each kind of person** in Canvas's Student View and with a teacher account: Home, a
   course's view, Requests. Students should see only their own things.
5. **Turn on only what you'll use this term.** Pilots (What's expected, official notes) start off; turn
   them on for the people trying them, and tell those people where to send feedback.
6. **GitHub and Google Cloud settings** in [REPO-SECURITY.md](REPO-SECURITY.md) are done, so only a
   reviewed change on `main` (or a release tag) reaches the live app.
7. **Backups and alerts** are on (Optional extras, above), and someone knows where the alert emails go.

## Your school's choices

The first time an Insights admin opens Insights, Home says **Finish setting
up Insights**: **Settings → Getting started and admins → Getting started** lists the
steps in order, ticks them off as they're done, and links to each.

**Make it look like your school.** Under **Logo and color**, upload your
logo or give its web address, and choose your school's color. Insights
uses them on every page, the documents it prints and the emails it sends.
(Or start a new copy with them: `color` and `logo_link` under `[school]` in
`school.example.toml`.) Insights keeps its own copy of the logo, served at
`/school/logo` (public, like the logo on your website), so emails and pages
inside Canvas never depend on another site.

Set your school's choices in Insights itself, on the **Settings** page:
the school's name, time zone and school-year start (Insights admins), the
accommodations, test times and absence reasons (Requests), flag thresholds
(Student support), departments (Scope & sequence), which college counseling
parts you use, and so on. They're stored with Insights' data, so a redeploy
never loses them. The course evaluation introduction is edited on Course
evaluations → Questions, and notes on graduation requirements on the 4-year
planner's Setup tab.

`SCHOOL_SETTINGS` and `SCHOOL_PROFILE` in `deploy/env.yaml` can also hold
these choices, as TOML in the format of `school.example.toml`, which is handy
for setting up a new copy in one go. If they do, **Settings → Getting started and admins
→ Setup check** lists any choice kept only there; choose **Keep in Insights**
to copy them into Insights, and then you can remove them from
`deploy/env.yaml`. (Order, lowest first: Insights' defaults, a profile file
in `insights/profiles/<canvas host>.toml` for forks, `SCHOOL_PROFILE`,
`SCHOOL_SETTINGS`, the Settings page.)

## Updating

Read [CHANGELOG.md](../CHANGELOG.md) for the releases since yours, and do any
**Upgrading** step it lists (new Canvas API scopes, re-saving the LTI key).
Then pull the release (`git checkout v1.2.0`, say) and run the same
`gcloud run deploy` commands for the service and the nightly job, and run
the **Setup check** (Settings → Getting started and admins).

The setup script does this for you: `python3 scripts/setup.py update` (or
`update v1.2.0` for a particular release) shows what's changed since your
version, then redeploys the service and the nightly job.

### Deploying automatically

Instead of running the update yourself, Cloud Build can deploy each new
release from GitHub (or every change to `main`, if you'd rather). It builds
the code and updates the app and the nightly job to it, keeping their
settings and secrets, so `deploy/env.yaml` stays in Cloud Shell. It uses
[deploy/cloudbuild.yaml](../deploy/cloudbuild.yaml), and fits easily in
Cloud Build's free monthly minutes.

The quick way, in Cloud Shell:

```
python3 scripts/setup.py autodeploy
```

It asks when to deploy, creates a deploy account, has you connect GitHub
once in the browser, then makes the trigger. By hand:

1. Create a service account (say `insights-deploy`) with **Cloud Run
   Developer**, **Artifact Registry Writer** and **Logs Writer** on the
   project, and **Service Account User** on the accounts the app and the
   nightly job run as.
2. **Cloud Build → Triggers → Connect repository**: GitHub (Cloud Build
   GitHub App), your copy of Insights only.
3. **Create trigger**: event *Push new tag* with the tag pattern
   `^[vV][0-9]+\.[0-9]+\.[0-9]+$` (or *Push to a branch*, `^main$`);
   configuration *Cloud Build configuration file*, `deploy/cloudbuild.yaml`;
   substitution `_REGION` set to your region; the service account from step 1.

Then publishing a release on GitHub (tagged like `v1.2.0`) deploys it.
Watch each run under **Cloud Build → History**. Read the changelog first for
any step needed in Canvas, and run the setup check after. To change
settings, edit `deploy/env.yaml` and use the manual deploy commands as
before; the next automatic deploy keeps what you set.

## Troubleshooting

| What you see | Likely cause |
| --- | --- |
| Deploying fails with "the default service account is missing required IAM permissions" or "Caller does not have required permission to use project" | Cloud Build's account can't build yet. Run the two commands at the start of [step 5](#5-deploy) (the setup script does this for you), wait a minute or two, and deploy again. |
| "Launch state is invalid or expired" | The launch took more than 10 minutes, or was replayed. Open the tool again. |
| "The launch cookie is missing" or "Your browser blocked Insights' cookie" | The browser blocks cookies inside Canvas (Safari's default, or a strict privacy setting). Allow cookies for the tool's address, or regenerate the LTI key with `--new-tab`. |
| "Insights doesn't recognize this Canvas installation" | Canvas launched it with a different LTI client ID (installing through Canvas Apps can create a new key). Add that ID to `LTI_CLIENT_ID`, comma separated, and redeploy. |
| "Tool is not configured for course launches" | The LTI key is missing the `custom_fields`. Re-paste the JSON from step 2. |
| "Canvas did not issue a token" | API key is off, the secret is wrong, or its Redirect URI doesn't exactly match `TOOL/oauth/callback`. |
| "Signed in as someone else" | The browser is signed in to Canvas as a different person than the one who launched. |
| "Your Canvas account can't read this course's grades" | Canvas permissions: the teacher's role can't view submissions in this course, or a scope is missing on the API key. |

Logs: **Cloud Run → canvas-insights → Logs**. The tool never logs student
data.
