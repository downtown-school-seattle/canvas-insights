# Connecting Blackbaud

Optional. With Blackbaud Education Management connected, Insights can:

- **Courses & rosters:** compare Canvas's courses, sections and class lists
  with Blackbaud's classes, and make the differences you tick, as you, in
  Canvas. An alternative to Blackbaud's paid Canvas integration and to
  uploading SIS files by hand.
- **Attendance (off unless an admin turns it on):** record a planned absence
  in Blackbaud's attendance, one record per absence, after you've seen exactly
  what will be sent.
- **4-year planner:** read advisories into Settings → 4-year planner →
  Advisees.
- **Scheduler:** fill in teachers' emails and courses' Blackbaud codes.

**The guide is in Insights itself:** open **Blackbaud → Setup** (Records
menu, for Insights admins). Each step shows whether it's done, the exact
values to copy, a **Check access** button, and the school's choices. This
page is the same steps for whoever deploys Insights, plus what happens
behind them.

## What Insights does and doesn't do

- **It reads Blackbaud with an account made for it** (step 5), through the
  SKY API. That connection can only send GET requests: the code has no way to
  send anything else with it, and a test checks.
- **It changes nothing in Blackbaud** except two things, each sent by a
  person with their **own** Blackbaud sign-in: an attendance record for a
  planned absence, once an Insights admin turns on recording them (step 10;
  the person needs the Attendance Manager role), and a person's school
  email, from [Account changes](FEATURES.md#account-changes), after Insights
  has made their Google account (the person needs a role that can edit
  users). Insights reads the email back, since Blackbaud has been known to
  accept an email change without keeping it. If a school turns it on (off
  by default), a third: new students from Ravenna added directly (each
  student and new parent as a user, the student's candidate record, and the
  family relationships), by an Insights admin with a role that can create
  users, candidates and relationships, after a preview. Insights keeps that
  sign-in for an hour at most, and never anything that could renew it.
- **It changes Canvas only where someone ticks a change and applies it**,
  with their own Canvas sign-in (a Canvas admin role). It never deletes
  anything in Canvas: removing a student makes their enrollment inactive,
  which can be undone, and a whole run can be undone.
- **Nothing runs on a schedule** here (the accounts job reads Blackbaud each
  night for Account changes and New students from Ravenna, if a school sets
  it up, and never writes to it). Home tells the people who run Courses &
  rosters when Blackbaud's rosters have changed since their last compare (a
  single small read every few hours, only while they're using Insights).
- **What it stores** (Firestore): the connection's tokens, encrypted; the
  setup choices; links between Blackbaud classes and existing Canvas
  sections; each compare and what was applied (names and Canvas IDs, never
  grades); who recorded an absence in Blackbaud, and when.

## The steps

1. **Register Insights with Blackbaud.** Someone with a Blackbaud ID signs in
   at [SKY Developer → My applications](https://developer.blackbaud.com/apps)
   and adds an application:
   - Application name: *Insights for Canvas*
   - Website URL: `TOOL` (Insights' address)
   - Redirect URI: `TOOL/blackbaud/callback` (exactly)

   Keep its **Application ID** and **Application secret**.
2. **Get a subscription key.** In SKY Developer, **My subscriptions**:
   subscribe to *SKY API Standard Edition* if it isn't there, and copy its
   **Primary key**. It allows 25,000 calls a day; a compare at a small school
   uses a few hundred.
3. **Give Insights the three values.** In Cloud Shell, in the Insights folder:

   ```
   python3 scripts/setup.py blackbaud
   ```

   It keeps the secret and the key in Secret Manager
   (`insights-blackbaud-secret`, `insights-blackbaud-key`), lets the app read
   them, puts `BLACKBAUD_CLIENT_ID` in `deploy/env.yaml`, and updates the app.
   Later deploys keep them. The nightly job never gets them.

   By hand instead: add `BLACKBAUD_CLIENT_ID` to `deploy/env.yaml`, create the
   two secrets, grant the app's service account *Secret Manager Secret
   Accessor* on them, and deploy with
   `--set-secrets ...,BLACKBAUD_CLIENT_SECRET=insights-blackbaud-secret:latest,BLACKBAUD_SUBSCRIPTION_KEY=insights-blackbaud-key:latest`.
4. **Allow the application in the school's Blackbaud.** A Blackbaud
   **Marketplace admin** goes to [Marketplace →
   Manage](https://app.blackbaud.com/marketplace/manage), chooses **Connect
   app**, and pastes the Application ID.
5. **Make an account in Blackbaud for Insights.** A platform manager adds a
   user (for example *Insights Integration*) with its own Blackbaud ID email
   that someone at the school can open. Give it only:
   - **SKY API Data Sync**: lets an application read through the SKY API,
     including students' host and student IDs.
   - **Schedule Manager**: years, terms, class and advisory rosters, and
     blocks.
6. **Connect.** An Insights admin chooses **Connect Blackbaud** on Setup.
   Blackbaud's sign-in opens in a new tab: sign in **as the account from step
   5** (a private window helps) and allow access. Setup then shows who it's
   connected as and any role it's missing. The connection renews itself each
   time it's used and lapses after a year unused; the setup check warns a
   month ahead.
7. **Check access.** Tries each read once and says what to fix.
8. **The school's choices** (on Setup):
   - the school levels to bring in;
   - which Canvas term each Blackbaud term goes in, per school year. Terms
     Canvas doesn't have yet are listed with Blackbaud's dates, and the ticked
     ones are made in Canvas as you (named like "2027-28 Full year") and
     chosen;
   - whether Canvas's SIS user IDs are Blackbaud user IDs, host IDs or
     student IDs (Insights works it out at the first compare);
   - names for new courses (`{course}`), course codes (`{code}`) and sections
     (`{course} ({label})`, where the label is the block, or Blackbaud's
     section identifier), and courses never brought in (advisory, say);
   - the Canvas account new courses go in;
   - blueprints for courses whose code or name matches, copying last year's
     course into new ones, and opening one-term courses on their term's dates;
   - whether to create Canvas accounts for students who have none, and their
     login method.
9. **Canvas permissions.** The people who run Courses & rosters (Settings →
   Courses & rosters) need a Canvas admin role. If the API key enforces
   scopes, add the Courses & rosters scopes in docs/SETUP.md to it and to
   `API_SCOPES`; Setup lists any that are missing.
10. **Recording attendance (optional, off).** Off unless an Insights admin
    chooses **Turn it on**: planned absences in Insights aren't attendance,
    and families report absences to Blackbaud the usual way. If it's on, the
    people who record planned absences (Insights admins, Requests' editors,
    and **Can see every planned absence** on Settings → Requests) need
    **Attendance Manager** on their own Blackbaud accounts, and choose the
    excuse to use on the Attendance tab.

## Importing next year's schedule from the Scheduler

The Scheduler doesn't write to Blackbaud. It makes the files that a Blackbaud
admin imports by hand in **Core → System tools → Data import**, so nobody
retypes sections and rosters.

1. On the Scheduler's **Export** tab, set the school year, school level and
   term names exactly as Blackbaud spells them.
2. Under **Sections columns**, choose a Blackbaud layout: *Academic
   Section-Insert, by course code* or, to bring blocks across too, *…with
   blocks* (then fill in **Schedule set**). Under **Student enrollments
   columns**, choose *Academic Enrollment, by student host ID*. Save.
3. On the build you're using, press **Ready for Blackbaud?**. It lists what
   would stop the import (students with no host ID, courses with no course
   code, repeated section identifiers, empty settings) and things to check
   (sections with no teacher, extra columns). When Blackbaud is connected it
   also reads Blackbaud (read only) to check the school year, level and term
   names, and which course codes aren't in Blackbaud's classes yet. New
   courses must exist in Blackbaud before their sections import.
4. Download **Sections** and import it into Blackbaud with the matching
   import type and scheme, then **Student enrollments**. Teachers and rooms
   aren't in Blackbaud's documented import layouts, so add them in Blackbaud.

Run a small test import first: Blackbaud's import pages are the final word on
which columns each scheme takes.

## How Courses & rosters matches things

- A **class** is a Blackbaud section with its later terms (the sections that
  share a lead section). It becomes one Canvas section with SIS ID
  `bb-<lead section ID>`, which doesn't change if the class moves blocks.
- Classes of the same course and length share one Canvas course with SIS ID
  `<year>-<course code>` (`2027-28-ALG1`); a one-term course adds its term.
- **Students** match on Canvas's SIS user ID: Blackbaud's user ID (on every
  roster), or the host ID or student ID, read from the extended user list
  (`/v1/users/extended`, base role 14; the plain `/v1/users` list leaves both
  out). IDs match ignoring spaces, case and leading zeros (`1234` = `001234`).
  If fewer than half of a compare's students match, the compare says so.
  **Teachers** match on email, so they need no SIS ID.
- An **existing Canvas section** (from earlier uploads) with mostly the same
  students is offered as a **link** (ticked at 80% or more). Linked once, it
  keeps its own SIS ID. Classes can also be paired by hand, or told to get a
  new section, on the Classes list.
- Before the year starts, a class's students are those of its first term;
  during the year, the current term's.

## Troubleshooting

- **"The application isn't allowed"** on Blackbaud's page: step 4.
- **Check access says a role is missing:** add it to Insights' account in
  Blackbaud (step 5), then **Connect again**.
- **"Students have no Canvas account matching their Blackbaud ID":** their
  Canvas SIS user ID is missing or different. Fix it in Canvas, or tick
  **Offer to create their Canvas accounts** on Setup.
- **A teacher "isn't in Canvas":** their Blackbaud email doesn't match their
  Canvas login or email.
- **A change says "Canvas refused":** the person applying needs a Canvas
  admin role, or the API key a scope (step 9).
- **Undo** leaves courses, sections and accounts it created in Canvas (empty,
  unpublished) for someone to delete there.


## Lists for academic records (optional)

The graduation audit and academic standing (Records → Academic records)
read grades from two **advanced lists**, because Blackbaud's School API only
lets students and parents read grades directly:

1. In Blackbaud, **Reporting → Manage lists → Manage basic and advanced
   lists → Add → Create advanced list**.
2. **Transcript list:** students' transcript grades, one row per student per
   course: the student's email (or first and last name), course code, course
   title, final grade, credits earned, school year. Filter it to current
   students.
3. **Grades list:** grades for each grading period, one row per student per
   course: the student's email (or name), course, grade, grading period.
4. Give the account Insights is connected with access to both lists (it
   needs the Platform Manager role, or read access to the list: List admin →
   Access).
5. In Insights, **Academic records → Setup**, choose each list and check the
   columns Insights found.

Insights reads a list only when someone runs the audit or makes the standing
lists, and never keeps the grades. A list that can't be read makes Blackbaud
pause the connection for a minute; try again after that.

## A list for class attendance (optional)

Class attendance (Support → Class attendance) reads absences and tardies
from an **advanced list**, because Blackbaud's attendance endpoint gives
absences one school level and one day at a time, and not by class:

1. In Blackbaud, **Reporting → Manage lists → Add → Create advanced list**,
   starting from the student and adding the attendance (absence) records for
   their classes.
2. One row per absence or tardy in a class: the student's email (or name),
   the class (group or section name), the date, the attendance or excuse
   type, and the term. Optional: the excuse category (excused or not) and the
   section teacher's email. Filter it to this school year and current
   students.
3. Give the account Insights is connected with access to it, as for the lists
   above.
4. In Insights, **Class attendance → Setup**, choose the list, check the
   columns and what each attendance type counts as, and set the lines.

Insights reads the list at most every four hours, when someone who uses Class
attendance opens Insights (or chooses **Read now**). It keeps each student's
counts per class for this year and when they reached a line; not the days,
the excuse types or any comments.
