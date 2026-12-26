# Docket: team tasks for faculty and staff

Docket is a place for the work around teaching: projects, tasks, who's doing
what and by when. It's part of Insights, but keeps to itself:

- **Only faculty and staff** can open it. Students and families don't see it
  in a menu, and are refused if they find its address.
- **Its data is in a database of its own**, apart from the one Insights keeps
  student records in.
- **Its code is in a folder of its own** ([docket/](../docket/)), and it's
  **off until an Insights admin turns it on**.

**Contents**

- [Setting it up](#setting-it-up)
- [Who can do what](#who-can-do-what)
- [What people can do in it](#what-people-can-do-in-it)
- [How it looks](#how-it-looks)
- [What it stores](#what-it-stores)
- [Switching it off](#switching-it-off)
- [Changing the code](#changing-the-code)

## Setting it up

Steps 1 and 2 are all it needs. The rest is optional.

### 1. Make its database

In Cloud Shell, in your copy of Insights (get the latest first; your
`deploy/env.yaml` stays as it is):

```
git pull
python3 scripts/setup.py docket
```

It makes a Firestore database called `docket` with daily backups, and tells
Insights about it (`DOCKET_DATABASE`). It asks for your school's **email
domains**: give every domain staff use. It also asks for a Google client,
which you can skip (press Enter) and add later by running it again.

By hand, it's:

```
gcloud firestore databases create --database=docket --location=REGION \
  --type=firestore-native --project PROJECT
gcloud run services update canvas-insights --region REGION --project PROJECT \
  --update-env-vars DOCKET_DATABASE=docket,DOCKET_DOMAINS=school.org
```

### 2. Turn it on

First check that your **Insights admins** are named, under **Settings → Getting started and admins** (or `INSIGHTS_ADMINS`): they're Docket's admins, and nobody
else is, however many people have an admin role in Canvas. With nobody named,
nobody can make teams.

Then turn on **Docket** under **Settings → What Insights does**. Until it has
its own place in Canvas's menu (step 3), it's in Insights' menu for faculty and
staff, the next time they open Insights from Canvas. An admin
makes the first team, under **Admin → Teams** in Docket.

### 3. Its own place in Canvas's left-hand menu

A Canvas developer key can add only one item to that menu, and Insights uses
its own. So Docket gets a second key, to the same address. A Canvas admin:

1. **Admin → Developer Keys → + Developer Key → + LTI Key.**
2. **Key Name:** Docket. **Redirect URIs:** `TOOL/lti/launch`
3. **Method: Enter URL**, with `TOOL/lti/docket.json`. **Save**, and switch
   the key **ON**. Note its **client ID** (the number under Details).
4. Add that client ID to `LTI_CLIENT_ID`, after Insights' own, separated by
   a space:

   ```
   gcloud run services update canvas-insights --region REGION --project PROJECT \
     --update-env-vars "LTI_CLIENT_ID=INSIGHTS_KEY DOCKET_KEY"
   ```

   Put the same value in `deploy/env.yaml`, so the next manual deploy keeps it.
   If you set `LTI_DEPLOYMENT_IDS`, add Docket's deployment ID there too.
5. **Admin → Settings → Apps → + App**, **By Client ID**, and paste Docket's.
   Install it in the school's top account, and make sure it says
   **Available** (the pencil beside "Installed in…"): an app that's installed
   but not available stays out of the menu.

`TOOL` is your Insights address (`TOOL_BASE_URL`).

**Who sees it:** Canvas shows the item to people who can manage a course, or
course content across the account. If some staff have an admin role without
either permission, they won't see it there. Once Docket has its own key,
Insights' menu leaves it out (Find, with Ctrl K, and Home still reach it);
tick **Also list Docket in Insights' menu** under Settings → What Insights
does to list it there too, or add a course content permission to their
role. Check with one person who doesn't teach.

### 4. Slack and email

Both come from Insights, with nothing more to set up:

- **Slack:** once Insights is connected to Slack (**Settings → Messages and links → Slack**), Docket sends people direct messages. To post new and
  finished tasks in a team's channel, name the channel on the team and invite
  the Insights app to it in Slack (`/invite @Insights`).
- **Email:** goes out the way Insights' own emails do, once the
  [notices job](SETUP.md#nightly-job-reminders-clean-up-and-dashboards) is set up.

Each person chooses what reaches them in Docket's Settings.

### 5. Google Calendar and Drive

Each person can connect their own Google account, to see their due dates on a
Docket calendar, make Docs from a task, upload files and find a file in Drive.
It needs a Google OAuth client:

1. In the Google Cloud console, **APIs & Services → Library**: turn on the
   **Google Calendar API** and the **Google Drive API**.
2. **OAuth consent screen:** choose **Internal**, so only your school's
   accounts can use it.
3. **Credentials → Create credentials → OAuth client ID → Web application.**
   Under **Authorized redirect URIs**, add `TOOL/docket/google/callback`.
4. Run `python3 scripts/setup.py docket` again and paste the client ID and secret.

Docket asks only for calendars and files it makes itself, and for the names
and links of other files (never what's in them). The Google account has to
have the same email address as the person's Canvas account.

### 6. Teams from a Google Group

A team can be everyone in a Google Group. For that, turn on the Cloud
Identity API in the project:

```
gcloud services enable cloudidentity.googleapis.com --project PROJECT
```

and a Google Workspace admin gives Insights' service account (the one the
`canvas-insights` service runs as) the **Groups Reader** admin role: Admin
console → Account → Admin roles → Groups Reader → Admins assigned → Assign
service accounts, with its email address. It's an admin role, not
domain-wide delegation: no scope to add. Without it, add people to teams in
Docket.

Docket adds no domain-wide delegation scopes. Each person's Google Calendar
and Drive (step 5) go through their own sign-in, with a Google OAuth **web
application** client; the delegation entries in the Admin console are for
service accounts and can't be used for that.

## Who can do what

| Person | Can |
| --- | --- |
| Insights admins | Everything: make teams, see every project (even private ones), and take people off Docket. They can't see tasks that belong to no project. |
| A team's leads | Add people to the team, and set up its request forms. |
| A team's members | Start projects, and change tasks in the team's open projects. |
| A project's leads | Change its settings, choose who's on it, archive it. |
| Other faculty and staff | See and comment on open projects. A private project doesn't exist for them. Ask any team for something with its request forms, and approve what they're asked to. |
| Students, families, people outside school | Nothing. |

Staff means anyone Canvas gives an admin role, or a teaching role without
also being a student. (A student who helps teach a course isn't staff.)

Faculty and staff join the first time they open Docket. To give someone tasks
before then, an admin adds their email under **Admin → People on Docket**.
Taking someone off that list closes Docket to them, once they're off its
teams and projects too; their tasks stay.

## What people can do in it

Projects as a **list, board, calendar, timeline or dashboard**; sections,
subtasks, milestones, labels, repeating tasks, tasks that wait on others,
several people on a task, comments with @mentions, files and links;
**My tasks** and an **Inbox**; **Goals** (from projects, or task by task) and **Workload**; search
(Ctrl K); **templates**; and **importing from Jira** (a CSV export).

## Ask a team, and approvals

**Ask a team.** On a team's **Request forms** tab, its leads add forms such as "Tech help",
"Facilities" or "Buy software or equipment", each sending to one of the team's projects. Anyone on staff
can fill one in from **Ask a team** in the menu, whether or not they can open that project. The request
becomes a task there, labelled *request*, with who asked in its description; the team's leads follow it and
hear about it in their Inbox. The person who asked sees it under **What I've asked** with only its status, who
has it and its date, and hears in their Inbox when it moves along. They see nothing else of the project,
not even its comments.

**Approvals.** Anyone who can change a task can ask one person at school to approve it (a field trip, a
purchase, a letter home): **Approval → Ask someone to approve** in the task. The approver sees it under
**Ask a team → To approve** with its title, description, project, dates and the note, even if they can't
open the project, and approves it or sends it back with a reason. While it waits, the task can't be marked
done. A request form can name an approver, so every request from it waits for their yes first. Every ask
and decision is in the task's history and Insights' audit log.

## Tasks from meeting notes

**Create → Tasks from meeting notes** (or a project's menu) takes notes pasted from anywhere: a Google Doc,
Meet's notes, an email. Docket picks out the action items with plain rules, no AI, and nothing is kept:
checkboxes (`[ ]`, `☐`; ticked ones are left out), lines starting with Action, To do, Next step or Follow
up, everything under a heading like "Action items" or "Next steps", and "Maya will …" or "@maya …" for
someone on the project. It fills in who from @name, "Name will", "Name:" or "(Name)" (a first name two
people share matches nobody), and when from "by Friday", "due 1/15", "before Jan 30" or "by end of week".
Each one can be unticked or corrected before **Add tasks**; they're labelled *meeting*, and each person
given some hears once.

## Templates

**Create → Project from a template** starts a whole project from work the school does every year, with
its sections, tasks, checklists, dependencies and milestones, and dates worked out for the school year (or,
for a person joining or leaving, from their first or last day). A date on a weekend moves to the Friday
before. Each template's tasks belong to roles ("Safety lead", "Technology lead"); choosing who holds each
role gives them those tasks, and each person hears once, not once a task. Any task can be left out, and a
project's menu can add a template's tasks to a project already going. Starting the same template twice in
one project adds nothing the second time.

Docket comes with these, written for any school (`docket/template_library/`):

| Template | Covers |
| --- | --- |
| Safety drills and emergency readiness | A drill every month with its checklist and log, the emergency plan, training, supplies, reunification, the end-of-year review |
| Blackbaud year-end rollover | Years and terms, people, graduating and promoting, rollovers in Blackbaud's order, the switch to the new year, checks before launch |
| Accounts and access at year end | Closing accounts and handing on files in June, new staff and students and the new year's access in August |
| Vendors and software contracts | The systems list and owners, renewals 90 days ahead, student data privacy agreements, usage, budget, admin audit |
| Student and staff devices | The refresh plan and budget, lease notice dates, summer collection, repair and recycling, re-imaging, handing out |
| Network, cameras and door access | The equipment list and end-of-life dates, summer backups and updates, failover and battery tests, access reviews |
| New staff member | Paperwork, accounts, device and keys before the first day; welcome, safety and check-ins after |
| Staff member leaving | Dates, handover and files before the last day; accounts, devices and final pay after |

They name roles, never people, and hold no passwords, codes or account numbers (the repository is public,
and a test checks). To keep the school's own version, start one, change it to fit, then choose **Save as
template** in the project's menu (leads only). Saved templates are listed for all staff under **Your
school's templates**, with the people on the project as roles matched to them again next time; whoever
saved one, or an admin, can delete it. A built-in template is a JSON file: `docket/project_templates.py`
explains the format, and the tests check every file.

## Tasks from things in Insights

**Add to Docket** is on these pages, for whoever can already see them:

| Page | The task starts as |
| --- | --- |
| School-year runbook, on each duty | The duty's name, date and note, for its owner |
| Course rollover | Getting the year's courses their content |
| Course setup | Getting the year's courses set up |
| Hand over work, once a colleague is chosen | "Hand over a colleague's work", private; neither it nor its link says who |
| Course catalog | Finishing the catalog |

Everything can be changed before it's added: the project, who it's for, the date, a note, and steps
(each becomes a subtask). The page then shows "In Docket: SYS-14, In progress" to people who can see that
task, and the task links back to the page.

Finishing the task doesn't finish anything in Insights; the runbook only points out that the task is
finished, so someone can mark the duty done. Nothing makes tasks by itself.

Nothing about a student can become a task: those pages have no button, and the server refuses them.
Changing that is a decision about student records, not only a code change (`docket/links.py` says why).

**Make a Docket project**, on the runbook, turns several duties into one project: tick them (all of August,
say), and each becomes a task for its owner on its next date. A duty that's done for this year is offered
for next year. Owners get one notice, not one for each task; anyone who isn't on Docket yet is named, so
their tasks can be assigned later. In a private project, the owners are let in.

## Docket around Insights

- **Home** has a card with each person's own Docket tasks that are overdue or due in the next week.
- **The bell** shows Docket's notices with Insights' own. Read in either place, they're read in both.
- **Find (Ctrl K)** finds tasks and projects the person can see, and starts a new task from any page.
- **Hand over work** lists a colleague's open Docket tasks with everything else they have, and moves the
  ticked ones; undoing the handover puts them back. It lists only tasks the person doing it could change in
  Docket. Private tasks, and tasks in projects they can't change, are only counted: the colleague, or
  someone on the project, passes those on. Leading a project isn't moved: change that on its Access page.
- **School dates** (breaks, exam weeks and events from the year ribbon) are on Docket's calendar, timeline
  and date picker. They only show; nothing stops someone choosing a date in a break.
- **Calendar links** (Your settings) can include the person's Docket due dates. It's off until they tick it,
  because task names then show to anyone who can see that calendar. Someone who has also connected Docket
  to Google Calendar would see those dates twice, so choose one.

The first time someone on staff opens Insights with Docket on, they go on Docket's people list and can be
given tasks.

## How it looks

Docket wears the same look as the rest of Insights, with nothing to set up:
the school's colors and logo (**Settings → Your school → Logo and
color**), Insights' typefaces, and each person's own choice of light or dark
and text size (**Your settings**). Changing light or dark in Docket changes
it across Insights too. Emails from Docket carry the school's logo and color.

## What it stores

Teams and their request forms, projects, tasks (with any approval on them), comments, goals, the school's own templates, each person's name, email and
choices, and (encrypted) each person's Google permission if they connect it.
Notification emails pass through Insights' outbox and are deleted once sent.

Docket isn't built for student records, and nothing in Insights about
students reaches it. But people can type anything into a task, and tasks in
an open project can be read by all faculty and staff. Decide, and tell
people, whether tasks may name students; use a private project where they do.

## Switching it off

Turn it off in the same place: it leaves Insights' menu and closes at once,
and its tasks are kept for when it's turned back on. To remove Docket's item
from Canvas, switch its developer key off.

## Changing the code

Everything is in [docket/](../docket/); its `__init__.py` says what each file
does, and `bridge.py` is the only one that knows about Insights. Its screens
are a separate front end from the rest of Insights:

```
cd docket/web && npm ci --ignore-scripts && npm run build   # its screens
python3 -m pytest docket/tests                              # its tests
python3 scripts/demo.py                                     # then open /demo/docket
```
