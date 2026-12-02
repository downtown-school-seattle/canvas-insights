# Setting up Insights

**The quick way:** open the repository in Google Cloud Shell (the button in
the README) and run `python3 scripts/setup.py`. It does steps 1 to 5 below
and the nightly job for you, prints what the Canvas admin needs, and is safe
to run again. `python3 scripts/setup.py update` updates to the newest
release. The rest of this guide is the same thing by hand, plus the optional
extras.

This guide deploys Insights on Google Cloud Run and connects it to Canvas.
You need:

- A Google Cloud project with billing turned on, and the `gcloud` CLI.
- A Canvas admin, for about 15 minutes.
- This repository.

The order matters a little: Canvas needs the tool's address, and the tool
needs the IDs Canvas gives you. So pick the address first, create the Canvas
keys, then deploy.

## 1. Pick the tool's address

Either works:

- **The Cloud Run address** (simplest). It's predictable before you deploy:
  `https://SERVICE-PROJECT_NUMBER.REGION.run.app`. With the commands below:
  `https://canvas-insights-PROJECT_NUMBER.us-west1.run.app`. Find your project
  number with `gcloud projects describe PROJECT_ID --format='value(projectNumber)'`.
- **Your own subdomain**, such as `https://insights.yourschool.org`. Cloud Run
  [domain mapping](https://docs.cloud.google.com/run/docs/mapping-custom-domains)
  supports `us-west1` but is still in Preview; Google recommends a load
  balancer or Firebase Hosting for production.

If the address changes later, update both Canvas keys and `TOOL_BASE_URL`.

Below, `TOOL` means that address, with no trailing slash.

## 2. Create the two Canvas developer keys

A Canvas admin does this in **Admin → (root account) → Developer Keys**.

### API key (lets the tool read Canvas as the teacher)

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

   Differentiation tags (reading them; leave out to skip tags):
   - `url:GET|/api/v1/courses/:course_id/group_categories`
   - `url:GET|/api/v1/courses/:course_id/groups`
   - `url:GET|/api/v1/group_categories/:group_category_id/groups`
   - `url:GET|/api/v1/groups/:group_id/users`

   Student support, the curriculum map and the 4-year planner (lists courses
   and people; earlier years of a course; its modules):
   - `url:GET|/api/v1/accounts/:account_id/courses`
   - `url:GET|/api/v1/accounts/:account_id/users`
   - `url:GET|/api/v1/courses`
   - `url:GET|/api/v1/users/:user_id/courses`
   - `url:GET|/api/v1/users/:user_id/profile`
   - `url:GET|/api/v1/courses/:course_id/modules`
   - `url:GET|/api/v1/courses/:course_id/modules/:module_id/items`

   Requests, work recovery and messages (the only ones that change Canvas
   besides tags): Canvas inbox messages, new due dates for an approved
   absence, and excusing work in a recovery plan:
   - `url:POST|/api/v1/conversations`
   - `url:POST|/api/v1/courses/:course_id/assignments/:assignment_id/overrides`
   - `url:PUT|/api/v1/courses/:course_id/assignments/:assignment_id/submissions/:user_id`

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

   After updating Insights, check the changelog for new scopes: a call Canvas
   doesn't allow fails for that one feature.

   Also check **Allow Include Parameters**: the tool asks for submission
   comments, rubric assessments and section due dates, which are include
   parameters.
5. **Save**, then switch the key **ON**.
6. Note the **client ID** (the number in the Details column) and the
   **secret** (Details → Show Key).

### LTI key (puts Insights in course navigation and "Insights" in the left-hand menu)

1. Generate the configuration:

   ```
   python scripts/canvas_config.py TOOL
   ```

   Add `--hidden` if the course tab should start hidden, so each teacher turns
   it on in Course Settings → Navigation. Insights opens inside Canvas; add
   `--new-tab` to open it in its own tab instead.
2. **+ Developer Key → + LTI Key.**
3. **Key Name:** Insights. **Redirect URIs:** `TOOL/lti/launch`
4. **Method:** Paste JSON, and paste the output from step 1.
5. **Save**, then switch the key **ON**.
6. Note its **client ID**.

## 3. Create the secrets

```
python scripts/generate_secrets.py
```

This writes `tool-private-key.pem` and prints a `SESSION_SECRET`. Store them
and the API key's secret in Secret Manager, then delete the `.pem` file:

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

printf '%s' 'THE_SESSION_SECRET' | gcloud secrets create insights-session-secret --data-file=-
gcloud secrets create insights-tool-key --data-file=tool-private-key.pem
printf '%s' 'THE_API_KEY_SECRET' | gcloud secrets create insights-api-secret --data-file=-
rm tool-private-key.pem
```

Give the tool its own service account that can read only those secrets:

```
gcloud iam service-accounts create canvas-insights --display-name "Insights for Canvas"
for s in insights-session-secret insights-tool-key insights-api-secret; do
  gcloud secrets add-iam-policy-binding $s \
    --member "serviceAccount:canvas-insights@PROJECT_ID.iam.gserviceaccount.com" \
    --role roles/secretmanager.secretAccessor
done
```

## 4. Fill in the settings

```
cp deploy/env.example.yaml deploy/env.yaml
```

Edit `deploy/env.yaml`: `TOOL_BASE_URL`, `CANVAS_BASE_URL` (your Canvas
address), the two client IDs, and the `SCHOOL_SETTINGS` block. If you didn't
enforce scopes on the API key, delete the `API_SCOPES` entry. `deploy/env.yaml`
is ignored by git.

If your Canvas is self-hosted or you're testing on Instructure's beta or test
environment, also set `LTI_ISSUER`, `LTI_AUTH_ENDPOINT` and
`LTI_PLATFORM_JWKS_URL` (see `insights/config.py`).

## 5. Deploy

From the repository folder:

```
gcloud run deploy canvas-insights \
  --source . \
  --region us-west1 \
  --allow-unauthenticated \
  --service-account canvas-insights@PROJECT_ID.iam.gserviceaccount.com \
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

## 6. Install it in Canvas

For a pilot, install it in one sub-account or a few courses rather than the
whole school:

1. In the sub-account (or course): **Settings → Apps → View App
   Configurations → + App**.
2. **Configuration Type:** By Client ID. Paste the **LTI key's** client ID.
   **Submit**, then **Install**.
3. Optional: to accept launches only from this installation, open the app's
   gear menu → **Deployment Id**, and put that value in `LTI_DEPLOYMENT_IDS`
   in `deploy/env.yaml`. Redeploy.

## 7. Try it

1. As a teacher, open a course. **Insights** appears in course navigation and
   opens inside the course.
2. The first time, Canvas asks to authorize Insights. Choose **Authorize**.
3. The views load, starting with Students. Use **Refresh** to re-read Canvas.

## Student support (optional)

Student support is a school-wide page: every
student in every current course, with the same support flags as the course
view, combined across courses. Each student opens to a page with their grade,
flags, missing work and recent teacher comments in each course, linked to the
course and to SpeedGrader.

- It appears as **Student support** in Canvas's left-hand (global) menu,
  shown only to account admins. There's no separate access list: it reads
  Canvas as the signed-in person, so each person sees only the courses their
  Canvas role can read.
- To see the whole school, a person's account role must be able to list the
  account's courses and read grades and submissions (read-only course access
  is enough). Courses they can't read are listed as skipped.
- It reads every current course (published, with students, in a term whose
  dates cover today; never the Default Term or other undated terms), six at a
  time. The first load takes a while (roughly 15 to 60
  seconds for a school of a few hundred courses); it's then kept in memory for
  ten minutes per person. Refresh reads Canvas again.

### Managing differentiation tags

Student support has a **Differentiation tags** view, and each student's page
has a tag grid:

- A tag is the same tag in every course when its tag set and name match
  ("Accommodations: Extended time"). The tags view lists every tag in current
  courses and the students who have it in some of their courses but not
  others, with buttons to add it where it's missing.
- On a student's page, check the courses where they should have each tag, or
  add a tag (an existing one, or a new name), and save. Insights creates the
  tag, and its tag set, in courses that don't have it yet.
- **Managing a tag everywhere.** On the tags view, **New tag** makes a tag
  (in a set, or on its own) in every course that needs tags. Each tag's
  **Rename or delete this tag** renames it in every course (if a course
  already has a tag with the new name, its students are moved into that one
  and the old tag is deleted: a merge), renames its tag set, or deletes it
  from every course after a confirmation.
- **Which courses need tags.** By default only *active* courses count toward
  gaps and get new tags: courses whose own Canvas start and end dates (when
  they have them) cover today, so a fall semester course in a year-long term
  stops counting when it ends. On the Settings page (Student support) this
  can be turned off, and courses that never need tags (advisory, study hall)
  can be left out with a pattern. Courses left out are listed on the tags
  view, and marked on each student's tag grid.
- Changes are made in Canvas as the signed-in person. Canvas only allows them
  in courses where that person's role can manage differentiation tags; each
  course reports whether it worked. Canvas records who made each change.
- Nothing is stored outside Canvas.

## Requests: test accommodations and planned absences

Everyone opens **Insights** from Canvas's left-hand menu (admins
land on Student support, with a Requests button; everyone else lands on
Requests).

- **Students** book accommodations for an in-class summative (from the list
  in `[requests]` in the school settings) at one of the standard start
  times, at least 24 hours ahead. Split accommodations (double time) book two
  sittings. If no standard time works, the request goes to the teacher, who
  sets a time. Each booking sends a Google Calendar invite to the student
  and the course's teachers; cancelling cancels the invite.
- **Students** plan absences: they choose dates and a reason, and see, for
  each class, the Canvas work due while they're out and in the week after,
  with space for their plan. The work list is read live from Canvas, so work
  a teacher adds later appears, marked "New since planned".
- **Teachers** see requests for their classes under "My classes". They
  approve their class's part of an absence plan or ask for changes, can add
  to the list, and can give the student new due dates, which Insights sets
  in Canvas for that student only.
- **Admins** also see the whole school.
- Notifications go to the Canvas inbox, so they follow each person's Canvas
  notification settings.

### Storage: Firestore

Requests have a status, so unlike the rest of Insights they're stored: in
Firestore (Native mode) in the same Google Cloud project, read and written
by the Cloud Run service account. No server to run. Turn on daily backups
(see "Backups and alerts" below), since Firestore doesn't keep any by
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
  --member=serviceAccount:SERVICE_ACCOUNT --role=roles/datastore.user
```

### Calendar invites (optional)

A service account can't invite people to calendar events on its own, so
Insights acts as one Google Workspace account (the *calendar organizer*)
that can edit the accommodations calendar.

1. Let the service account sign its own sign-ins (no key files):
   ```
   gcloud services enable iamcredentials.googleapis.com calendar-json.googleapis.com --project PROJECT
   gcloud iam service-accounts add-iam-policy-binding SERVICE_ACCOUNT \
     --member=serviceAccount:SERVICE_ACCOUNT --role=roles/iam.serviceAccountTokenCreator --project PROJECT
   gcloud iam service-accounts describe SERVICE_ACCOUNT --format='value(uniqueId)'
   ```
2. In the Google Admin console (super admin): **Security → Access and data
   control → API controls → Manage domain-wide delegation → Add new**. Client
   ID: the `uniqueId` from above. Scope:
   `https://www.googleapis.com/auth/calendar.events`.
3. Set `ACCOMMODATIONS_CALENDAR_ID` (Calendar settings → Integrate calendar
   → Calendar ID) and `CALENDAR_ORGANIZER` (an account with "Make changes to
   events" on that calendar) in `deploy/env.yaml`.

Without these two settings, requests still work; there are just no invites.

### Teachers' email addresses

Canvas doesn't let students read teachers' email addresses, so Insights
remembers each person's email when they open it from Canvas. A teacher who
has never opened Insights isn't on calendar invites yet; they get a Canvas
inbox message about the booking instead.

## Curriculum map

Scope and sequence, vertical alignment and cross-cutting themes, for
curriculum review and accreditation. Teachers open it from **Curriculum
map** at the top of Requests (it shows for anyone who teaches a current
course); admins also see it in Student support.

* **Teachers** write a page for each course they teach: a description and
  units, each with a description, about how many class sessions, essential
  questions (or enduring understandings), example summatives, materials and
  texts, links to other courses, and checks against the shared lists (skills,
  themes, or any list the team adds), each with a sentence on how it shows up.
* **Summatives come from Canvas** (assignments marked "(S)" or in a summative
  group): title, due date and a type from keyword rules on the title, which
  teachers can correct. Never grades or anything about students. Canvas only
  lets teachers read their own courses, so a copy of each course's summatives
  is kept with the map and refreshed when its teacher or an admin opens it.
  The map covers every course that runs this school year, including a
  semester that's already over.
* **Earlier years of the same course.** A course code (M500) is the same
  course whoever taught it. On a course page, **Earlier years of M500** →
  **Look for earlier years in Canvas** reads the Canvas courses with that
  code from the last eight years (every teacher's for curriculum leads and
  admins, a teacher's own otherwise), and their summatives can be chosen as a
  unit's examples alongside this year's. Leads can read every course's
  earlier years at once on Progress (**Read earlier years of every course**).
  **Start from last year** keeps the examples last year's page chose.
* **Start units from Canvas modules.** For teachers who organize Canvas by
  unit: while editing a course page, **Start units from Canvas modules** lists
  the modules of this course's Canvas courses (this year's and earlier
  years'). Each ticked module becomes a unit, in order, titled like the module
  (a leading "Unit 3:" is dropped), with the summatives inside it as the
  unit's examples. Modules named like weeks or resources ("Week 4", "Start
  here", "Resources") start unticked. Only module and item titles are read;
  nothing changes in Canvas, and nothing is saved until the teacher saves.
* **Courses from earlier years.** A course that isn't running this year
  (taught every other year, or last offered a while ago) can still go on the
  map: under **Add a course from an earlier year** at the bottom of the map,
  find its Canvas course from an earlier year and add it. Its summatives come
  from that course, and its Canvas teachers (and whoever added it) can write
  its page. Curriculum leads and Canvas admins can add any course; teachers
  can add their own. **Take off the map** removes it again (a page already
  written is kept).
* **Who sees what.** Every teacher can read the map, alignment and the
  across-departments view. A page that's still a draft, and the comments on a
  course, are visible only to that department's teachers and curriculum leads
  until the page is marked ready. Completion figures and the self-study
  documents are for curriculum leads. Students can't open it. Earlier school
  years are kept read-only.
* **Curriculum leads** (and Canvas admins) keep the shared lists under
  **Shared lists**: the lists themselves (Skills and Themes to start; add
  Outcomes or anything else), their items, departments, and courses that
  aren't in Canvas (intensives, PE, service). Items can be renamed (units
  stay connected), retired (kept on the units that use them) or merged (every
  unit moves to the one kept, sentences combined). Each school year keeps its
  own copy of the lists, so later changes never rewrite an earlier year.
  A Canvas admin names the leads on the **Settings** page, by picking them
  from Canvas.
* **Departments** come from course codes, set on the Settings page (or in the
  school settings file as the starting point). A lead can move any single
  course in Shared lists.

It uses the same Firestore database as Requests (collections `cmap_meta`,
`cmap_pages`, `cmap_evidence`) and no extra Canvas scopes. Nothing in it
uses AI.

## Settings

**Insights admins.** On the Settings page, **Insights admins** names the
people who run Insights. Only they can name people for the other areas,
change every area, see every student's requests and run school-wide reads.
Until anyone is named, every Canvas admin counts, including custom roles
(an "Advisor" role given to teachers, say), and admins see a warning.
Optionally, `INSIGHTS_ADMINS` in `deploy/env.yaml` lists Canvas user IDs
who are always admins and can't be removed on the Settings page, so someone
can always get back in. Changes apply on each person's next click. Course
evaluation reviewers are always named separately.

Day-to-day settings can be changed inside Insights, with no redeploy, on the
**Settings** page (linked from Requests, Student support and the curriculum
map for anyone allowed to change something):

* **Requests:** accommodations, the note shown for each, extended-time
  sittings, test start times and length, notice needed, absence reasons and
  how many days of work after an absence are listed.
* **Student support and course views:** the flag thresholds, and (under
  Advanced) how summatives, formatives and block labels are recognized.
* **Curriculum map:** departments from course codes. Its lists live on the
  map itself.
* **4-year planner:** who keeps the planner, and who the advisors are. The
  requirements and course list live on the planner's Setup tab.

Canvas admins can change everything, and name other people for each area,
picked by name from Canvas: for example the student support lead for
Requests, and the curriculum leads for the curriculum map. People are matched
on their Canvas user id, which they can't change themselves, never on an
email address. Patterns that could make matching take forever (a repeated
group that repeats, like `(a+)+`) are refused when saved. Changes are checked before they're
saved, logged with who made them, and apply within about half a minute.
Bookings and absences already made keep what was chosen at the time. A value
set back to the settings file's goes back to following the file.

The settings file (`SCHOOL_SETTINGS` or `SCHOOL_SETTINGS_PATH`) still gives
the starting values. The school's name and time zone, the left-hand menu
label (which must match the Canvas developer key) and everything in
deployment settings (Canvas address, keys, calendar, Firestore) stay out of
the Settings page on purpose. Overrides are kept in the Firestore collection
`app_settings`.

## 4-year planner

Students see their own path to graduation: every course they've been a
student in on Canvas (by term: a year-long course is a credit, a semester
half), what they're taking now, and the years ahead they plan from the
course list. Advisors approve each year's plan. Course requests still happen
in your student information system.

* **Who sees what.** Students: only their own plan. Advisors list only current students (in at least one active course); plans of students who have graduated or left stay stored. **Advisors** (named on
  the Settings page): every plan; they approve plans and write notes. People
  named to **change** the planner: also record transfer credit, PE and
  service hours and waivers, correct how a course counts, and keep the
  requirements and course list. Canvas admins: everything, plus reading every
  student's courses from Canvas at once. Other staff see nothing.
* **Requirements.** Start from the defaults (the 2026-27 handbook: English
  4, language 2 with one credit at level 3 or higher, math 3, science 3 with
  two lab credits, history 3, art 1, health ½, PE 1½, interdisciplinary 1,
  electives 5; 10 service hours a year; 30 PE hours is half a credit), then
  change them on the planner's **Setup** tab. Credit beyond a requirement
  counts as electives.
* **Subjects from course codes.** E, L (the digit is the level), M, S (lab),
  SHW or W, H, A or AD, ID; anything else is an elective. A course on the
  Setup course list overrides this, and one course for one student can be
  corrected on their plan.
* **Class year** comes from the school email (`name28@` is the class of
  2028) unless it's set on the student's plan.
* **What's stored.** Firestore collections `planner_students` (one document
  per student: course names, codes and terms from Canvas, plans, records,
  notes and a change history) and `planner_meta`. No grades are read: a
  course counts once its term is over, unless someone marks it no credit.
* A student's courses are read from Canvas with their own sign-in when they
  open the plan (at most every 6 hours). Advisors see what was last read;
  a Canvas admin can read every student at once from the Students tab.

### Summer courses

A student who'll take a course for credit over the summer (Algebra 2, so
they can take Precalculus next year) plans it in the year that follows it:

- In **Plan next year**, switch **Adding to** to **Summer before grade N**,
  say where if you know, and click the course. It shows as a dashed
  "Summer" course after what they've taken, and next year's options move up
  as if it's done. Switch back to the year to choose what comes next.
- On the four-year view, **Add a course** in a future year has **Summer before
  grade N, for credit**.
- Once it's done, record it under **Summer course** in the student's records,
  with where, what it counts toward and the credits.

### Global Online Academy

If students take Global Online Academy courses, tick **Global Online Academy
courses** on Settings → 4-year planner (or `goa = true` under `[planner]` in your profile). Then:

- On the planner's **Setup** tab, paste this year's GOA courses under **Add
  Global Online Academy courses** (one per line: name, what it counts toward,
  credits; a bare name is a ½-credit elective), or tick **GOA** on any course
  in the list. Save changes.
- Students see a **Global Online Academy** group when they add a course, and
  can type in a GOA course that isn't listed yet. GOA courses show as GOA on
  the plan and in the next-year view.
- GOA runs its own Canvas, so finished GOA courses aren't read from Canvas:
  record them under **Global Online Academy course** in the student's
  records, with what they count toward and the credits.

### Advisors and advisees

Advisories usually live in the school's information system (Blackbaud, for
example), not Canvas, so they're set on **Settings → 4-year planner**: add the
advisors, then give each student their advisors in the **Advisees** table.
A student can have more than one advisor: add or remove each one, or tick
several students and add or remove an advisor for all of them. For the first
setup, export advisees from your information system and paste the rows: each
line a student (name, "Last, First" or school email) and their advisor or
advisors (name or email, in more columns, separated by ";", or on another
line for the same student). Each student pasted gets exactly the advisors
named. Insights shows what matched before saving. Insights only lists students it
already knows, so read every student from Canvas on the planner first.

Advisors' student list then opens on "My advisees", a sent plan goes to
each of the student's advisors as a Canvas message and onto their Home page, and
advisors can read their advisees' work recovery plans. Untick "Advisors can
open every student's plan" to limit advisors to their own advisees.

## Course evaluations

Students evaluate their courses inside Canvas, from **Course evaluations**
in Insights.

* **Reviewers** (Settings → Course evaluations) are the only people who
  see responses. Being a Canvas admin isn't enough: admins choose the
  reviewers, and add themselves if they review. Reviewers start each term
  (which fixes that term's questions), see every response without names,
  can reveal a name when they need to follow up (logged with a reason), can
  hide a comment from the teacher, and share each course's results with its
  teacher. They can also change the questions for future terms.
* **Teachers** open the evaluation for one of their courses now (for so many
  minutes, in class) or at a set time, see how many students have answered,
  and see their results once a reviewer shares them: averages, a bar for
  each statement, comments (shuffled per question, never names), and their
  earlier terms.
* **Students** see open evaluations for their own courses and answer once.
  As on the old form, a section's comment is required when they disagree
  with something in it.

**BigQuery.** Set `EVALS_BIGQUERY_TABLE` (for example
`CourseEvals.Student_Responses`) and the nightly job appends new
responses to it in the same columns as before (teacher and course as named
on each course's review page, `school_year` like `2026-2027`, the rating
labels as text). A new question gets a new column; a reworded one keeps its
column. A `response_id` column is added so rows can be traced. With
`BIGQUERY_DATASET` set, one row per answer also goes to
`course_eval_answers` there, with a 1–5 `answer_value`. The job also reads
older results from the table (counts only, no names or comments) so
teachers see their earlier terms.

The job's service account needs to write to that dataset:

```
bq show --format=prettyjson $PROJECT:CourseEvals > /tmp/ds.json
jq --arg sa "$JOB_SA" '.access += [{"role":"WRITER","userByEmail":$sa}]' /tmp/ds.json > /tmp/ds2.json
bq update --source /tmp/ds2.json $PROJECT:CourseEvals
```

Stored in Firestore: `evals_meta`, `evals_terms`, `evals_windows`,
`evals_responses`, `evals_history`. Responses keep the student's name and
email (the form always has: "confidential, not anonymous").

## Your school's choices

Set your school's choices in Insights itself, on the **Settings** page:
the school's name, time zone and school-year start (Insights admins), the
accommodations, test times and absence reasons (Requests), flag thresholds
(Student support), departments (Curriculum map), which college counseling
parts you use, and so on. They're stored with Insights' data, so a redeploy
never loses them. The course evaluation introduction is edited on Course
evaluations → Questions, and notes on graduation requirements on the 4-year
planner's Setup tab.

`SCHOOL_SETTINGS` and `SCHOOL_PROFILE` in `deploy/env.yaml` can also hold
these choices, as TOML in the format of `school.example.toml`, which is handy
for setting up a new copy in one go. If they do, **Settings → Insights admins
→ Setup check** lists any choice kept only there; choose **Keep in Insights**
to copy them into Insights, and then you can remove them from
`deploy/env.yaml`. (Order, lowest first: Insights' defaults, a profile file
in `insights/profiles/<canvas host>.toml` for forks, `SCHOOL_PROFILE`,
`SCHOOL_SETTINGS`, the Settings page.)

## Setup check

**Settings → Insights admins → Run the setup check** checks this copy of
Insights and says how to fix anything that isn't right: the version, storage
(Firestore), your Canvas sign-in, every Canvas API scope Insights reads with
(tested live on one course), whether Copy link knows Insights' Canvas link,
calendar invites and the summary email (both optional), when the nightly job
last ran, and school choices kept only in the deployment. It never changes
Canvas, so scopes that would (messages, new due dates, excusing work,
managing tags) are listed but not tried. Run it as a Canvas admin after
setting up and after each update.

## Home, and switching parts off

Insights opens on **Home** from Canvas's left-hand menu: what's waiting for
the person (absence plans to approve, work recovery parts to fill in,
questionnaires, letter requests, evaluations to review), then a link to each
part they can use. It reads only what Insights keeps, never Canvas, so it
opens at once; Student support is one click away and reads Canvas only when
opened.

**Refresh** in the menu bar gets the latest without leaving the page: it
reloads just Insights, on the same page and view. (Student support and course
views have their own Refresh, which also reads Canvas again.) Reloading the
whole Canvas page opens Insights afresh, so within half an hour of last using
it, Insights takes the person back to the page and view they were on, with a
**Go to Home** link. Signing in to Canvas again also comes back to the same
view. Where someone was is kept in their own browser only.

**Copy link** in the menu bar (staff only) copies a link to the page and view
someone is on, such as a student's profile, to send to a colleague. Insights
runs inside Canvas, so the address bar only ever shows Canvas's link to the
tool; the copied link is that Canvas link with the page added
(`launch_url=…?go=/students#2003`). Opening it signs the colleague in through
Canvas as usual, and they see the page only if they could already open it.
Insights learns the Canvas link from launches, through the developer key's
`canvas_tool_id` custom field (`$Canvas.externalTool.global_id`); after
updating Insights, open the developer key in Canvas and save it again (or
re-enter the config URL) so Canvas sends the new field. Until then, an admin
can paste the link from the address bar under Settings → Insights admins →
**Links to pages**.

The first time someone opens Home, a short **New to Insights?** box explains
what Waiting for you means, how they'll hear about new things, and where to
find a student (students get their own version). **Got it** hides it for
good, on every device.

Insights admins can switch off any part the school doesn't use on
**Settings → Insights admins → What Insights does here**: planned absences,
test bookings, Student support, the curriculum map, the 4-year planner,
course evaluations, work recovery and college counseling. A switched-off part
leaves the menu and its API refuses; its data stays until it's switched back on.

Pages keep what they've read for a minute or two in the browser tab, so going
back and forth doesn't wait on Canvas again; any change clears it.

## Work recovery

For a student coming back from a long absence (a hospital stay, a family
crisis) or joining mid-year. Name the **coordinators** on Settings → Work
recovery. A coordinator starts a plan: the student, the dates, and their
classes (read from Canvas when the coordinator's role can list a student's
courses, otherwise from the 4-year planner's copy; a course can also be added
by its Canvas ID). Each class's teachers get a Canvas message.

Teachers open the plan from Home or Work recovery. The work due in Canvas
while the student was out (and for "Days of work shown after an absence"
afterwards), or everything due before a new student joined, is listed with
whether the student turned it in. They mark each piece required (with a date),
modified, excused or already done, add anything Canvas doesn't list, and share
it with the student. Optionally Insights excuses the excused items in the
gradebook and gives the student the new due dates in Canvas, as that teacher
(needs the submissions `PUT` scope and the overrides scope in the API key).

Students see one list across their classes, soonest first, and tick items
off. Coordinators see every plan, who hasn't filled in their part, send
reminders, and close the plan when the student is caught up. Plans are kept in
`recovery_plans`; no grades are stored.

## College counseling

Name the **counselors** on Settings → College counseling. Counselors choose
there which grades see College counseling in the menu and keep a college list
(juniors and seniors to start; the grade comes from the class year in the
student's email, as the 4-year planner reads it). Any other class sees it only
while a questionnaire is open for them. Which classes can ask for letters is
set on the Letters page. Teachers see it once a student asks them for a
letter.

A questionnaire can be **shared with letter writers**: once a student sends
it, any teacher that student asks for a letter sees their answers on the
letter request. The activities template is shared by default; switch it off
on the questionnaire for anything meant only for counselors.

Counselors also choose the **parts in use**: questionnaires, college lists
(with deadlines and results), letter requests to teachers, and counselor
notes. A school that uses Scoir or Naviance for lists and letters can keep
just the questionnaires; anything switched off disappears for everyone and
its saved data stays put. A **Notes for the Insights admins** box on the same
page lets counselors say what to keep, change or remove; it's saved with
their name in the settings history.

- **Questionnaires.** Counselors build them (or start from the activities
  reflection, the post-conference survey or the senior checklist), choose the
  class years and a due date, and open them. Students save as they go and send
  when done. Counselors see who hasn't answered (copy their emails), every
  answer, counts for multiple-choice questions, and a CSV.
- **College lists.** Each student keeps theirs: plan (ED, EA, RD…), deadline
  and where it stands. Counselors see every deadline in the next 45 days and,
  for any class, results by college and by plan.
- **Letters of recommendation.** Students pick from the teachers Canvas says
  they've had and answer the teacher's questions once per teacher; the teacher
  gets a Canvas message, reads the answers in Insights, accepts or declines,
  and marks the letter sent. Counselors see each teacher's load and students
  with fewer than two teachers writing.
- **Each student's page** brings it all together, with private counselor
  notes.

File uploads (like a birth certificate for the diploma name) aren't part of
it: keep those in a form tool. Stored in `counsel_meta` and `counsel_students`.

## Academic support (EAP)

Name the **academic support team** (for example the Academic Dean and the
Director of Student Support) on Settings → Academic support. Admins are on it
too. Only the team starts a plan, and only by hand: Insights never flags or
starts one on its own.

- **Starting a plan.** Choose the student, the kind (Extra Accountability
  Procedures, Academic Warning, or Delayed Course Advancement) and why. By
  default Insights reads the student's grades and late, missing and low work
  from Canvas as a starting point. "Low" means a score under the cut-off on
  Settings → Academic support (73% by default, a C-).
- **The plan.** Meeting notes, likely causes (team and advisor only), the
  immediate steps with who does them and by when, the procedures that apply,
  a longer-term plan, and the team's confirmation.
- **Teacher input.** The team picks classes; their teachers get a Canvas
  message and see only that student's plan's input box.
- **Check-ins.** The team or the advisor adds a note and, by default, a fresh
  Canvas snapshot, so the trend in late and missing work shows at a glance.
- **Who sees what.** The student's advisor (from Settings → 4-year plan →
  Advisees) reads the plan, ticks their own steps and checks in. The student
  sees the reasons, steps, procedures and longer-term plan, writes a
  reflection and ticks their steps; the team can hide a plan from the
  student. Contact with the family is logged for the team only.

Stored in `eap_cases`.

## Students: one student at a glance

**Students** (in the menu for staff) lists the students someone works with
and opens a profile for each: current classes, advisor, and a card for each
part of Insights that's switched on. Everything comes from what Insights
keeps, so it opens at once; grades and missing work stay in Student support,
which the profile links to for those who can open it.

Staff who can open profiles also get a **Find a student** box in the menu
bar on every page; it searches the same list.

Each card shows only what that person would see in that part of Insights:

| | Admins | Student support editors | The student's advisor | A teacher |
|---|---|---|---|---|
| Absences and tests | all | all | all | their classes only |
| Work recovery | all | all | all | plans with their classes |
| Academic support | summary | (if on the team) | summary | only if asked for input |
| 4-year plan | yes | yes | yes | no |
| College counseling | yes | (if a counselor) | no | letters asked of them |

Editors of an area (Requests, Work recovery, Academic support, 4-year plan,
College counseling) see that area's card for every student. A teacher with
nothing tied to a student has no profile to open. Students don't use
profiles: their Home page already shows everything about them.

## Former students

On **Settings → Insights admins → Former students**, admins see students who
have graduated (their class year has passed) or aren't in any active course,
from the 4-year planner's last read of Canvas (read every student again
first). Between terms, when nobody is in a course, only graduates are listed,
so a current student is never offered. For each, it shows what Insights still
keeps.

Tick students (or a whole class), choose what to delete (4-year plan and
profile, absences and test bookings, work recovery, academic support, college
counseling), **Download their records** as JSON if the school keeps them,
then **Delete for good**. College counseling is unticked to start, so past
classes stay in Results by college; delete it another year. Each deletion is
logged in the settings history. Course evaluation answers are anonymous and
aren't affected.

**Someone who's left still shows as current?** Students count as current
while they're in any active Canvas course, so one they're never taken out of
(Health, an advisory) keeps them current. Under the same heading, Insights
lists courses that are the only active course for some students; choose
**Doesn't count** and those students move to Former students (stored as
`not_current_courses` on the 4-year planner's settings; **Count it again**
undoes it). For a single student, find them and **Mark as left** with the
date they left; **Undo** puts them back. Canvas isn't changed either way, so
remove them from the course in Canvas too.

Student support follows the same rules, so it doesn't list former students
Canvas still has enrolled. It leaves out students marked as left, students
in a class year that has already graduated (from the class year the 4-year
planner read for them), and courses marked **Doesn't count**. While classes
are running, it also leaves out a student whose only courses have ended. The
page says how many it left out. Class years and "left" come from the 4-year
planner, so read every student from Canvas there first.

## Usage: is Insights helping?

Insights admins open **Usage** from Home (or Settings → Insights admins) to
see two things:

- **Who opens what:** how many different people opened each part of Insights
  each week, staff and students separately. Only counts are kept: each
  person becomes a code that changes every week, so no one's activity can be
  looked up, and there's nothing per teacher.
- **Is it working:** figures from the records Insights already keeps, over
  the last 120 days. How long work recovery plans take to fill in and how
  often a reminder was needed; how quickly absence plans are decided, and
  whether before the absence; how many tests needed a teacher to choose a
  time; whether late and missing work falls on academic support plans;
  questionnaires answered; 4-year plans sent and approved; how many people
  chose a weekly summary email or none.

With `BIGQUERY_DATASET` set, the nightly job also copies these into
`insights_usage` (replaced each night) and `insights_outcomes` (one set of
rows a night, so you can chart the trend) for dashboards. Stored in
`usage_weekly`.

## Messages to teachers and students

Insights sends Canvas inbox messages from the person who did something (a
student planning an absence, a coordinator starting a recovery plan), and
the nightly summary email below. Under Settings → Insights admins →
**Messages and emails**:

- **Messages and calendar invites to students** are off until you turn them
  on, so you can roll Insights out to staff first. Students still see every
  decision on their own pages.
- **First asks** to teachers go out right away as one Canvas message per
  teacher, naming all their classes involved. Or leave them to the next
  summary email, for fewer messages (only while the summary is on).
  Updates, cancellations and a coordinator's Remind button always go right
  away.

Teachers can also set Canvas's own notification preferences for
conversation messages (right away, daily, weekly) under Account →
Notifications in Canvas.

In a school profile, the same live under `[notifications]`: `students`,
`first_notice` ("now" or "digest") and `teacher_summary`.

## Nightly job: reminders, clean-up and dashboards

One Cloud Run job, run once a day from the same code, does three things.
Each is skipped until it's set up, and one failing doesn't stop the others.

* **The summary email:** one email to each teacher or advisor listing
  everything waiting on them across Insights (absences to approve, tests
  that need a time, work recovery parts, input on academic support plans,
  letter requests, advisees' 4-year plans). It's sent on a weekday only when
  something is new or due within two days, plus a roundup on Mondays, from
  `REMINDER_SENDER` (or the calendar organizer) through Gmail. Each person
  can choose weekly or none at the bottom of their Home page; admins can turn
  it off for everyone under Settings → Insights admins → Messages and emails.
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

Then in the Google Admin console (super admin): **Security → Access and data
control → API controls → Manage domain-wide delegation → Add new**, with the
job account's `uniqueId` and only the scope
`https://www.googleapis.com/auth/gmail.send`. Keep the web app's entry to
`https://www.googleapis.com/auth/calendar.events` alone.

Keep the list of people with roles on the Google Cloud project short: anyone
who can deploy code or act as these service accounts could use the
delegation.

## Backups and alerts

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

## Guides for students and staff

Short how-to guides, ready to paste into a faculty handbook or share with
students, are in [docs/guides](guides/README.md).

## Troubleshooting

| What you see | Likely cause |
| --- | --- |
| "Launch state is invalid or expired" | The launch took more than 10 minutes, or was replayed. Open the tool again. |
| "The launch cookie is missing" or "Your browser blocked Insights' cookie" | The browser blocks cookies inside Canvas (Safari's default, or a strict privacy setting). Allow cookies for the tool's address, or regenerate the LTI key with `--new-tab`. |
| "Insights doesn't recognize this Canvas installation" | Canvas launched it with a different LTI client ID (installing through Canvas Apps can create a new key). Add that ID to `LTI_CLIENT_ID`, comma separated, and redeploy. |
| "Tool is not configured for course launches" | The LTI key is missing the `custom_fields`. Re-paste the JSON from step 2. |
| "Canvas did not issue a token" | API key is off, the secret is wrong, or its Redirect URI doesn't exactly match `TOOL/oauth/callback`. |
| "Signed in as someone else" | The browser is signed in to Canvas as a different person than the one who launched. |
| "Your Canvas account can't read this course's grades" | Canvas permissions: the teacher's role can't view submissions in this course, or a scope is missing on the API key. |

Logs: **Cloud Run → canvas-insights → Logs**. The tool never logs student
data.

## Updating

Read [CHANGELOG.md](../CHANGELOG.md) for the releases since yours, and do any
**Upgrading** step it lists (new Canvas API scopes, re-saving the LTI key).
Then pull the release (`git checkout v1.2.0`, say) and run the same
`gcloud run deploy` commands for the service and the nightly job, and run
the **Setup check** (Settings → Insights admins).
