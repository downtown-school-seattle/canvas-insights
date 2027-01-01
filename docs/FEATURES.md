# How Insights works, part by part

For Insights admins and the people who run each part: what each part does,
who sees what, what it stores, and the choices your school makes. Setting
up is in [SETUP.md](SETUP.md); short how-to guides for students and staff
are in [guides](guides/README.md).

Most choices are made on Insights' **Settings** page; each part below says
which.

**Contents**

- [Home and the menu](#home-and-the-menu)
- [Your settings and how Insights looks](#your-settings-and-how-insights-looks)
- [Settings and who can change what](#settings-and-who-can-change-what)
- [Your school's look, and getting started](#your-schools-look-and-getting-started)
- [In each course: the course view](#in-each-course-the-course-view)
- [Course catalog: the program of studies](#course-catalog-the-program-of-studies)
- [AI use disclosures on assignments](#ai-use-disclosures-on-assignments)
- [Test & project calendar: busy days, before they happen](#test--project-calendar-busy-days-before-they-happen)
- [Course setup: the school's checklist, inside each course](#course-setup-the-schools-checklist-inside-each-course)
- [Course rollover: what next year's courses start with](#course-rollover-what-next-years-courses-start-with)
- [Canvas tools: earlier courses for teachers, and a check-up](#canvas-tools-earlier-courses-for-teachers-and-a-check-up)
- [Academic records: graduation audit, course requests, standing](#academic-records-graduation-audit-course-requests-standing)
- [Arrivals & exits](#arrivals--exits)
- [Docket: team tasks for faculty and staff](#docket-team-tasks-for-faculty-and-staff)
- [Guides on involved pages](#guides-on-involved-pages)
- [Messages and emails](#messages-and-emails)
- [Requests: test accommodations and planned absences](#requests-test-accommodations-and-planned-absences)
- [Student support](#student-support)
- [Class attendance: absences by class, with lines that alert advisors](#class-attendance-absences-by-class-with-lines-that-alert-advisors)
- [Students: one student at a glance](#students-one-student-at-a-glance)
- [Work recovery](#work-recovery)
- [Academic support](#academic-support)
- [4-year planner](#4-year-planner)
- [Scheduler](#scheduler)
- [Blackbaud: courses, rosters and attendance](#blackbaud-courses-rosters-and-attendance)
- [College counseling](#college-counseling)
- [Course evaluations](#course-evaluations)
- [Scope & sequence](#scope--sequence)
- [Former students](#former-students)
- [Usage: is Insights helping?](#usage-is-insights-helping)

## Home and the menu

Insights opens on **Home** from Canvas's left-hand menu: what's waiting for
the person (absence plans to approve, work recovery parts to fill in,
questionnaires, letter requests, evaluations to review), then a link to each
part they can use. It reads only what Insights keeps, never Canvas, so it
opens at once; Student support is one click away and reads Canvas only when
opened.

**Today**, beside what's waiting, is the day on one sheet: the dates marked
on the year ribbon, who's away from the person's classes, accommodated tests
at their times and summatives due. With Blackbaud connected it's laid out by
the person's **classes** at their times (block and room), with each away
student, test and summative set under the class it belongs to (matched by
course name; anything that doesn't match stays in its own list). The class in
progress is marked **Now**. Class times are read from Blackbaud's schedule
for the next two weeks with the school's reading connection, at most every
six hours, when someone opens Home (the page doesn't wait for it). A student
sees their own classes.

**The year ribbon**, under the menu bar, shows the school year's weeks:
terms (from Canvas), the breaks, exam weeks and events an Insights admin marks
on **Settings → Your school → Dates on the year ribbon**, today, and how
many summatives fall in each week. Staff can open the Test & project calendar
at a week.

**The menu bar** has the pages the person can use (grouped into **Support**,
**Courses**, **Records** and **Admin** for those with many; links that don't fit on one
line move into a **More** menu), then **Find**, the **bell**, **Refresh**,
**Copy link**, **Settings** (for those who can change something) and their
initials for Your settings. The icons say what they do when pointed at.

**Refresh** gets the latest without leaving the page: it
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
can paste the link from the address bar under Settings → Messages and links →
**Links to pages**.

The first time someone opens Home, a short **New to Insights?** box explains
what Waiting for you means, how they'll hear about new things, and where to
find a student (students get their own version). **Got it** hides it for
good, on every device.

Insights admins can switch off any part the school doesn't use on
**Settings → What Insights does → What Insights does here**: planned absences,
test bookings, Student support, Scope & sequence, the 4-year planner,
course evaluations, work recovery, college counseling, academic support, the
Scheduler, Blackbaud, and AI use disclosures. A switched-off part
leaves the menu and its API refuses; its data stays until it's switched back on.

Pages keep what they've read for a minute or two in the browser tab, so going
back and forth doesn't wait on Canvas again; any change clears it.

**The new look.** Pages are being rebuilt (in React) in a new look, page by
page: Home, Requests, Students (profiles), a course's own view inside
Canvas, the Scheduler, Student support, Work recovery, College counseling,
Academic support, Arrivals & exits, Academic records, Class attendance, the
Course catalog, the Test & project calendar, Course rollover, Course setup,
Course evaluations, the 4-year planner, Scope & sequence, Canvas tools, Blackbaud,
Usage, Settings and Your settings: every page. In the new look, something opened from a list (a planned absence or schedule
change, a student, a work recovery or support plan, a checklist, a course, a
teacher, a section) opens in a **side panel** beside the list rather than a page of its
own (a student's profile opens wider, for the term at a glance, with **Open
the full profile** for more room), with
↑ ↓ (or j and k) to go to the next one; the panel is in the page's address,
so Back closes it and a copied link opens it. Edits collect in a bar that
says what isn't saved, with **Save** (or Ctrl S) and **Discard**, and leaving
with unsaved changes asks first. Tables sort by any column and find as you
type, and remember both, with where you were, for the tab. Each view has its
own address (`/scheduler/courses`, `/scheduler/run/<id>/grid`), so Back and
Forward move between views and links to a view work. An Insights admin
chooses the look for the school (**Settings → Your school → The new
look**, on by default), and each person can choose for themselves on **Your
settings → Pages**, or from the menu under their initials (**Switch to the
classic look**). Pages without a new look yet are unchanged, and every page
keeps its classic version, so either look can be gone back to.

**Pages keep themselves current.** Home, Requests, Work recovery, Academic
support, College counseling, Course evaluations, Arrivals & exits and Class
attendance read their lists again every minute and a half while open and in
view, and when someone comes back to the tab, and redraw only if something
changed. They wait while someone is typing, has a menu open, has unsaved
changes or an **Undo** showing; a page nobody has touched for 20 minutes
stops until someone does. The bell's count updates every few minutes.

**Changes show at once.** Ticking a step (a course's setup checklist, a work
recovery plan, an academic support plan, an arrival's checklist, Getting
started) and putting a Home card away happen on screen straight away, and
Insights is told after; if it refuses, the change is put back with the
reason. Forms with a note or a choice still wait for their answer.

**Today, pins and putting things away.** Home opens with the date and what's
due today or needs the person soon, then their pinned pages. Each waiting
card has a **⋯** menu: **Done**, **Snooze until tomorrow**, **Snooze for a
week**, or **Not mine**, with **Undo**. A card put away comes back when it
changes (a new count or detail) or when its snooze ends; **put away** at the
end of the list brings any back. Kept in `people_prefs.home_hidden`.
**New in Insights** shows the newest changelog entries once, until **Got
it**.

**Notifications and what's new.** The bell in the menu bar keeps a copy of
every notice Insights sent the person (by email or Canvas message): subject,
first lines, link, who it was from and when; the badge counts unread ones,
and opening the bell marks them read (the last 60 are kept, `inbox`). Home
marks cards **New** that weren't there on the person's last visit, and a
student's profile marks what was added since the person last opened it,
with a line saying how many and since when (`people_prefs.home_seen`,
`seen_students`).

## Your settings and how Insights looks

Everyone has **Your settings** (their initials, top right):

* **Colours**: light (the default, to match Canvas around it), dark, or the
  device's setting. The school colour has a lighter version for dark pages.
* **Text size**: normal, large or larger; the whole page scales.
* **Lists and tables**: comfortable or compact.
* Whether they get the summary email, and whether step-by-step guides start
  by themselves on involved pages.
* **Slack** (once an admin connects it): notices in Slack and by email, in
  Slack instead of email, or not in Slack.
* **Calendar link**: a private address to subscribe to in Google Calendar
  (**Add to Google Calendar**) or any calendar app, with the person's
  accommodated tests, students away from their classes, summatives due, the
  school's dates and, if they choose, their class times from Blackbaud. A
  student's has their own tests, absences, due dates and classes. Student
  names are left out (the calendar says "a student" and the class) unless
  the person turns them on, since calendars are often shared and the link
  works for anyone who has it. **Make a new link** stops the old one;
  **Turn the link off** stops it altogether. Insights keeps only a hash of
  the link, so it's shown once, when it's made (a lost link is replaced). A
  link pauses when its person hasn't opened Insights for 60 days (it starts
  again when they do), and is turned off when someone's work is handed over
  or the accounts check finds their Google account suspended or them gone
  from the school's records. Calendar apps check the link every few hours. If the school
  already sends accommodated tests as Google Calendar invitations, tests
  start unticked. An Insights admin can switch calendar links off for the
  school (Settings → What Insights does here).

Kept per person (`people_prefs`) and copied into the session, so pages are
drawn with them by the server. Across Insights: one set of named colours,
status badges with an icon as well as a colour, stronger focus outlines,
reduced motion when the device asks for it, and a favicon (the school's logo
when there is one).

**Finding your way.** **Ctrl+K** (⌘K on a Mac), or **Find** in the menu
bar, opens quick jump: every page the person can use,
students (for staff who can look them up), common actions ("Start an
arrival, exit or new staff checklist", "Try a due date"…), pinned pages and
the last few opened in this browser. **Pin this page to Home** keeps a page
at hand (pins are kept in `people_prefs`; recents only in the browser).
**Where Insights opens** (Your settings): the
page to start on when opening it from Canvas, unless the person was
somewhere else in the last half hour (Insights takes them back there).

**Tables, phones and feel.** Every results table sorts by any column, with
headings that stay at the top. On phones, rows become cards with each value labelled; the top menu is
one row to swipe, and a tab bar at the bottom has Home, Find (quick jump),
Requests and You; buttons are big enough to tap. Pages show the shape of what's
loading, notes can offer **Undo**, and "read from Canvas" times read "2 hours
ago".

**Printing.** Any page prints (or saves as a PDF) with a letterhead (the
school's logo and name, and the date), without the menu or buttons, with
folded parts opened and nothing cut across pages; quick jump has **Print this
page**. **Settings** has a search box across every area (a setting, a list of
people, a word), and Insights admins see **Everything that changed**, every
area's history in one list with a find box. A finished checklist says so.

### Little surprises

A few quiet touches for staff, on unless someone switches them off in Your
settings (students never see them): small marks on the year strip for the 100th
school day, the last day before winter break and the last day of school (with
a line when you point at them, or on the day); the words **credits** and
**recess** in Find; **life** (or **conway**) in Find, which starts Conway's
Game of Life behind the page in the school's colours, with a glider gun, a
scatter of cells at the sides, and buttons to pause, step, draw cells and
stop (Esc stops it too; it starts paused for anyone who turns motion down); a line the first time Home has nothing waiting that day, or
the runbook is done for the year; five quick clicks on the wordmark; the odd
playful word after an undo; and a gentler "page not found". None of them makes
a sound or prints, and only the Game of Life moves, when someone asks for it.

## Settings and who can change what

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
**Settings** page (the sliders icon at the right of the Insights menu, for
anyone allowed to change something):

* **Requests:** accommodations, the note shown for each, extended-time
  sittings, test start times and length, notice needed, absence reasons and
  how many days of work after an absence are listed.
* **Student support and course views:** the flag thresholds, and (under
  Advanced) how summatives, formatives and block labels are recognized.
* **Scope & sequence:** departments from course codes. Its lists live in
  Scope & sequence itself (Shared lists).
* **4-year planner:** who keeps the planner, the advisors and their
  advisees, Global Online Academy courses, and courses that don't make a
  student current. The requirements, subjects from course codes and the
  course list live on the planner's Setup tab.
* **Work recovery, Academic support, College counseling, Course
  evaluations, Scheduler, Courses & rosters:** who runs each, plus each
  part's own choices (described in its section below).
* **AI use disclosures:** the form's wording and the morning reminder (see
  [AI use disclosures](#ai-use-disclosures-on-assignments)).
* **Insights admins:** the school's name, time zone and school-year start,
  which parts of Insights are in use, messages and emails, links to pages,
  former students, and the [setup check](SETUP.md#setup-check).

Canvas admins can change everything, and name other people for each area,
picked by name from Canvas: for example the student support lead for
Requests, and the curriculum leads for Scope & sequence. People are matched
on their Canvas user id, which they can't change themselves, never on an
email address. Patterns that could make matching take forever (a repeated
group that repeats, like `(a+)+`) are refused when saved. There are no Save
buttons: a switch or choice saves as soon as it's made, typing saves once you
move on from that card (or leave the page), and adding or removing a person
saves at once with an Undo. Each card's footer says what was saved, or what to
fix. Changes are checked before they're saved, logged with who made them, and
apply within about half a minute.
Bookings and absences already made keep what was chosen at the time. A value set
back to the deployment's (or Insights' default) goes back to following it.

Choices can also start in the deployment's settings (see
[Your school's choices](SETUP.md#your-schools-choices)); the Settings page
wins over them, and the setup check offers to copy them into Insights.
Deployment facts (the Canvas address, keys, calendar, Firestore) stay out of
the Settings page on purpose. Settings are kept in the Firestore collection
`app_settings`, with a history of every change.

## Your school's look, and getting started

* **Logo and color** (Settings → Your school → Logo and color). The logo
  is uploaded (PNG, JPEG, GIF, WebP or SVG, under 700 KB; the type is read
  from the file itself, and SVGs with scripts are refused) or copied from a
  web address (https on the public internet only, never a private address,
  following a few redirects). Insights keeps its copy in Firestore
  (`app_meta/logo`) and serves it at `/school/logo` with a version in the
  address, so a new logo shows straight away and the pages' content security
  policy needn't allow images from other sites. It shows above the school's
  name on every page, inline at the top of downloaded documents, and at the
  top of emails. The color replaces Insights' blue for links, buttons and a
  band along the top of each page, document and email; it must give white
  text 4.5:1 contrast, and a lighter one is refused with the nearest darker
  shade suggested.
* **Emails** now go as plain text plus an HTML version with the school's
  logo, color and name; mail clients pick whichever they show.
* **Getting started** (top of Settings → Getting started and admins): the setup steps
  in order, each worked out from what's already set (the school's name
  changed from the default, admins named, someone named for a part,
  departments set, Blackbaud connected, the last setup check with nothing
  failing) or, for choices to look over, marked done by an admin. Logo and
  color and Blackbaud are optional. Insights admins see **Finish setting up
  Insights** on Home until the rest are done, unless they hide it.

## In each course: the course view

Teachers open Insights from a course's menu in Canvas. Its tabs:

- **Setup**: the school's checklist for getting the course ready (see
  [Course setup](#course-setup-the-schools-checklist-inside-each-course)).
- **Students**: every grade, comment and rubric comment for each student,
  with a score trend and support flags (several missing assignments, a low
  grade or summative average, scores dropping, often late, nothing turned in
  lately; the thresholds are in Settings → Student support and course views).
- **Grading**: what's waiting to be graded and for how long, turnaround, how
  much graded work has a comment, and **Scores**: for each assignment, how
  many graded scores fell in each 5% band (red below the low-grade line),
  with the median marked, on one scale for the whole table.
- **Missing work** and **Blind spots**: paper work nobody marks missing,
  graded work with no due date, unpublished work past due.
- **Gradebook check**: whether each Canvas gradebook is finished for a grading period (nothing turned in but ungraded, past due without a score, and so on). It checks Canvas before grades go anywhere; it isn't report cards.
- **AI disclosures**: see [AI use disclosures](#ai-use-disclosures-on-assignments).

Any view narrows to a grading period, a section, a differentiation tag,
summative or formative work, or one assignment group. Everything is read
from Canvas as the teacher, kept in memory for two minutes so filters are
quick, and never written down (Setup keeps only its ticks; AI disclosures
keep what students wrote).

## Course catalog: the program of studies

Under Courses → **Course catalog**, for Insights admins and the people who
can change the 4-year planner's settings.

* **Made from what Insights keeps.** Courses come from the 4-year planner's
  course list (what students plan from: code, name, department, credits,
  lab, level, what it comes after, notes; courses not offered or taken before
  joining are left out), and each course's description and units from Scope
  & sequence (this year's page). Departments follow the graduation
  requirements' order, which close the catalog.
* **The editor**: title, the year it's for, an introduction, and which
  departments and courses are in it; courses without a description are
  flagged, with where teachers write them.
* **The catalog** (`/catalog/view`): a print-ready page with the school's
  logo and colour, contents, each department on its own page when printed.
  **Print or save as PDF**.
* **A link for families** (`/catalog/p/<token>`): readable without signing
  in, and only the catalog; a new link turns the old one off, and it can be
  turned off. Not indexed by search engines.
* Kept (`app_meta/catalog`): the cover, the year, what's left out, the link's
  token.

## AI use disclosures on assignments

The school's AI use disclosure form, built into Canvas assignments, in place
of a box students copy into their work.

- **Asking for it**: at the bottom of an assignment's **Edit** page in
  Canvas, a teacher ticks **Ask students for an AI use disclosure** (a new
  assignment is saved first). Or, in Insights in the course, **AI
  disclosures** → tick the assignments. Quizzes and discussions work the same.
- **Filling it in**: students see the form at the bottom of the assignment:
  **No AI tools were used**, or one row per tool (the tool, what they used it
  for, a link if there is one), with what the disclosure covers, then they
  sign by typing their name (the date is added). After they submit, Canvas
  reloads the page and the form asks for it straight away. They can change
  it until the work is graded. For group work, each member fills in their
  own.
- **In SpeedGrader**: each disclosure (and each change) is also posted as a
  comment on the student's submission, from their own Canvas account, so it
  sits beside the work and stays in Canvas.
- **Who has**: Insights in the course → **AI disclosures** lists each
  assignment that asks for one, with who filled it in, who submitted without
  one and who hasn't submitted yet, what each student wrote, and how many
  used AI.
- **Reminders**: tick students (those who submitted without one are ticked
  already) and **Remind**: a Canvas message from the teacher to each, shown
  before it's sent. **Remind automatically** (on unless the teacher turns it
  off, per assignment) emails a student the morning after Insights sees they
  submitted without one, once; this needs "Messages and calendar invites to
  students" on and the sending account. Insights keeps no one's Canvas
  sign-in, so it can't check Canvas overnight: it knows about a submission
  when the student is on the assignment page, or when the teacher opens the
  course in Insights. Students also see it on their Home.
- **The wording**: Settings → **AI use disclosures** has every line of the
  form (title, the two choices, column names and examples, what it covers,
  the signature and group-work notes) for admins and the people they name;
  an empty box keeps the default, which follows the school's 2026–27 form.

Kept: which assignments ask for one, what each student wrote with their
typed name and when, and who submitted without one until they fill it in.
Switch it off in Settings → What Insights does.

## What's expected: saying what's often left unsaid

Some students take an instruction literally ("annotate everything" means
every line) or can't tell how much is enough, and asking feels risky. What's
expected puts the missing parts in plain words. Nothing is generated: every
word comes from a teacher or from the school's own list.

**Off until someone turns it on**, in two halves (Settings → **What's
expected**, for admins and the people they name there, such as the director
of student support): **teachers' tools** and **what students see**. Teachers
can fill in cards while students' half is still off; their cards wait.

- **The card**: at the bottom of an assignment's **Edit** page in Canvas, a
  teacher fills in what they want of: about how long it should take (and,
  optionally, when to stop and bring what they have), how much is enough,
  what done looks like, what can be skipped, and an example. Students see it
  under the assignment (above the AI use disclosure, when there is one).
- **Instruction words**: Settings → What's expected has the school's meanings
  for words teachers use ("annotate", "summarize", "brief response"…), each
  with its other forms. When an assignment's description uses one (matched
  word for word, not guessed), its meaning shows on the card. A teacher can
  change a word's meaning for their course from the Edit page; Settings lists
  every change, and how many cards use each word. The starting meanings are
  placeholders for student support to rewrite.
- **A second look**: when the saved description uses a word from the
  school's list ("everything", "thoroughly", "in detail"…), the Edit page
  quotes the sentence and asks the teacher whether they meant it literally.
  **Add to the card** puts what they meant on it ("Everything: here it means
  whatever stands out to you"); **I meant it literally** puts it away. Only
  that teacher sees it, and nothing is counted.
- **For the students who need it most**: choose the differentiation tags that
  mean clear, explicit directions, and the Edit page tells the teacher how
  many of the class have one (a number, no names).
- **"How much is enough?"**: a student asks privately (how much is enough,
  how long, which parts matter most, or what done looks like, with an
  optional note). The course's teachers see it on Home and answer it on
  **Student questions** (under Courses). The answer goes to the student as a
  Canvas message from the teacher and shows under the card for them; ticked,
  it also goes on the card for the whole class, without the student's name.
- **Coming up**: the Edit page lists the course's next assignments and which
  have a card with a time. Course setup has a matching check, "Assignments
  due in the next two weeks say about how long they take", for schools that
  add it to their checklist.

- **Next year**: when a course is copied from last year's (Course rollover, or
  Courses & rosters), its assignments get last year's cards, matched by
  assignment name, along with the course's changed word meanings. Answers
  shared with last year's class stay behind, and a card a teacher has already
  started is never replaced.

Kept (`wx_cards`, `wx_overrides`, `wx_questions`): each card's words, which
instruction words the description used, answers shared with the class, each
course's changed meanings, and students' questions with their answers. The
description is read from Canvas each time and not kept; no grades or work.

## Test & project calendar: busy days, before they happen

Under Courses → **Test & project calendar**, for all staff.

* **Major work** is what Insights already calls summative (a "(S)" title or
  the school's summative pattern on the title or group), published, with a
  due date, from a week ago to eight weeks ahead.
* **Each school day, by class year**: how many students have major work
  due, and how many have a heavy day (3 or more by default; admins can
  change it). A teacher also sees **Your students**. Choosing a day lists
  what's due across courses and, for a teacher, which of their own students
  have a heavy day and why.
* **Try a date**: before setting a due date, how many of a course's
  students already have major work that day, and who would reach the line.
* **Reading.** Every course is read with an account-wide Canvas sign-in
  (Insights admins and the Canvas tools people), when one of them opens the
  calendar or Home and the last read is over 12 hours old, or **Read Canvas
  now**. Kept (`workload_courses`): each course's name, teachers, student IDs
  and its major assignments' names and dates. No submissions or grades.

## Course setup: the school's checklist, inside each course

Insights admins and the Canvas tools people write the checklist under
Courses → **Course setup**; teachers see it as **Setup**, the first tab of
Insights in each course.

* **Items.** Each has a title, help for teachers, where to do it (a path in
  the course, like `/settings`, or a web address such as the handbook), and
  whether it counts toward done. It's done when Insights sees it in Canvas,
  or when the teacher ticks it. Insights can check, with the teacher's own
  sign-in: the Syllabus page has something on it; the home page is a page
  they wrote (Pages front page); a module is published; a grading scheme is
  on; assignment groups are weighted; the course is published. A starter
  checklist is there until the school writes its own.
* **In the course.** Setup shows each item with its help, what Insights
  checks, and **Do it in Canvas**; **Check again** reads Canvas again. With
  a date set, the tab opens first from three weeks before (and after, until
  done), and teachers see "Finish setting up …" on Home.
* **Every course** (for a year's Canvas terms, as Courses & rosters uses):
  each course's progress and what's left. **Check these courses in Canvas**
  reads them with the person's own sign-in; **Remind their teachers**
  previews one Canvas message per teacher listing what's left in each course,
  then sends them.
* Kept: the checklist (`app_meta/course_setup`) and per course
  (`course_setup`) the ticks, the last checks, teachers, and when it was last
  read and reminded. Nothing about students; nothing changed in Canvas.

## Course rollover: what next year's courses start with

Under Courses → **Course rollover**. Works on the Canvas courses in a
year's terms (the ones Courses & rosters uses), alongside Courses &
rosters: it never creates, renames or deletes a course or changes who's in
one, and copies only into a course with no modules or assignments that isn't
getting a blueprint.

* **Every course** (Insights admins, the Canvas tools and Courses & rosters
  people): each course of the year, grouped by its content (still empty,
  copying now, has content, gets its blueprint), with its teachers and what
  it'll start with: its teacher's choice, else last year's course of the same
  code. **Copy content into empty courses** is two steps: tick the courses,
  then check the summary and **Copy**. Copies are followed to done or failed;
  a failed one shows on Home and can be copied again.
* **Ask teachers first** (per year, with a date): Courses & rosters then
  leaves that year's new courses empty, and teachers see "Choose what your
  courses start with" on Home. Each picks last year's course (the school's
  choice), one of their own earlier courses, or nothing; copying from their
  own course they can do at once (**Copy it now**). The rest are copied from
  Every course.
* **Dates move.** Every copy, Rollover's or Courses & rosters', shifts due
  and availability dates from the old course's start and end to the new
  one's (`date_shift_options`). If either course has no dates, they're
  removed (or kept, a setting), so nothing arrives due last year.
* Kept: `app_meta/rollover`, `rollover_choices`, `rollover_copies` (source,
  migration, state, how dates moved, who), `rollover_targets` (the year's
  courses and teachers, for Home).

## Canvas tools: earlier courses for teachers, and a check-up

Under Courses → **Canvas tools**, for Insights admins, the people named
for **Canvas tools** on Settings → Who handles what, and the Courses &
rosters people. Changes are made with the person's own Canvas sign-in, so
they need a Canvas admin role.

* **Earlier courses for teachers.** Find a teacher: Insights lists earlier
  Canvas courses with the same course codes as what they teach now (in
  Canvas), by year. Tick them, choose a role (Designer by default: they can
  look and copy, and aren't listed as the course's teacher; or Teacher or
  TA) and until when, and **Give access**. Once a course or its term has
  ended Canvas won't let anyone add people from its People page, so
  Insights adds a section of its own to the old course, named for the
  teacher, whose dates override the course's and term's
  (`restrict_enrollments_to_section_dates`), and enrolls the teacher there.
  If Canvas still refuses (some term settings), Insights moves the course's
  end date to tomorrow for the moment it takes to enroll them, then puts it
  back, and says so. After the date the course is read-only for them, which
  still lets them copy from it. **Remove now** deletes the enrollment and
  the section. Teachers ask from Scope & sequence (Earlier years of a
  course → **Ask for access to these courses in Canvas**); requests show on
  Home and at the top of the tab. Kept: `course_access` (who, which course,
  the section and enrollment, until when, by whom) and
  `course_access_requests`.
* **Check-up.** **Run the check-up** reads every course in the account once
  and lists, each with why it matters: unpublished courses in a term that
  has started, with students (**publish**); courses that ended more than 120
  days ago but still let students take part (**close**, as End of term does
  for recent ones); courses with students and no teacher; courses in the
  Default Term with students (**move** to this year's term when there's
  exactly one); people who are both a student and a teacher in a current
  course; and empty courses (no students, nothing in them, made over a month
  ago: **delete**, never ticked for you; Canvas admins can restore them).
  Fixes are ticked, confirmed, made as the person, and **Undo** reverses
  every fix from that check-up. The last five check-ups are kept
  (`checkup_runs`).

## Academic records: graduation audit, course requests, standing

Under Records → **Academic records**, for Insights admins and the people
named for the 4-year planner, Arrivals and exits, or Academic support.

* **Grades come from Blackbaud lists.** Blackbaud's School API only lets
  students and parents read grades through its grade endpoints, so the school
  builds two advanced lists in Blackbaud (Reporting → Manage lists): a
  **transcript list** (each student's courses with the final grade, credits
  earned and school year) and a **grades list** (each grading period's
  grades). Setup lists the ones the connected Blackbaud account can read
  (`GET /v1/lists`) and reads a chosen one (`GET /v1/lists/advanced/{id}`, a
  thousand rows a page); columns are found by their names and can be chosen
  by hand. Students are matched to the 4-year planner's students by email,
  then name. **Grades are never stored**: a list is read when someone runs
  the audit or makes the standing lists, the result is shown to them, and
  only when and by whom it ran is kept.
* **Graduation audit.** Each current student's plan counted again with the
  transcript: a course Blackbaud shows with a grade that earns no credit
  (F, NC, W, WF, I, E by default; set on Setup) stops counting, Blackbaud's
  credits replace Canvas's, and credit Blackbaud has that Canvas doesn't
  (summer, transfer) is added. Seniors short of a requirement come first,
  with what Blackbaud changed and what the plan alone would have shown.
* **Course requests.** A window for next year's plans: the year, when
  requests are due (and optionally open from), and a note. While it's open
  students see the deadline on their 4-year plan and on Home until they send
  the year to their advisor. The page shows where every current student's
  plan stands, sends a Canvas message to those who haven't sent theirs (only
  when messages to students are on), and downloads a CSV. Approved plans go
  to the Scheduler with Bring in 4-year plans, as before.
* **Academic standing.** For one grading period of the grades list: high
  honors and honors (a GPA on a 4-point scale, weighted by credits when the
  list has them, and a lowest grade), academic probation (failing grades,
  several grades below a line, or a GPA below a line) and students to watch
  (grades below a line), each with why. The school sets the rules on Setup.

## Arrivals & exits

For the people named for **Arrivals and exits** on Settings → Who handles what (often the registrar and the academic dean), and Insights admins: one
checklist per student joining or leaving partway through the year, under
Records → **Arrivals & exits**. Choose joining or leaving, the student
(from the 4-year planner's list, people who've opened Insights, or Canvas; an
arriving student not in Canvas yet can be typed in), and their first or last
day.

* **Arriving:** Canvas classes (this student's changes in the newest Courses
  & rosters compare, with any section or course they need first, made from
  the checklist with the same Apply, as the person), an advisor (from the
  planner's advisees), accommodations, transfer credit on the 4-year plan, a
  work recovery plan for what they missed, and teachers told.
* **Leaving:** their active Canvas student enrollments, listed and made
  inactive after a confirmation (never deleted; Canvas can switch them back
  on), open work recovery and academic support plans, upcoming absences, test
  bookings and schedule changes, advisor and teachers told, and records sent.
* Steps Insights can see tick themselves off; the rest are ticked by hand,
  with who and when. Home lists open checklists with steps left (urgent
  within three days of the date). Stored in `transitions`: the student's
  Canvas ID and name, the date, notes, ticks and a history. Never grades.

* **New staff.** The third kind: a teacher or staff member joining (from
  Canvas, or by name before they're in it). Its steps: a Canvas account;
  their Canvas courses (teaching enrollments, which Courses & rosters makes);
  earlier courses to learn from (Canvas tools access); their courses through
  Course setup's checklist (once they have courses); a mentor, chosen from
  staff; handbook and policies; Insights lists for their role; and 30-, 60-
  and 90-day check-ins from the first day. Insights ticks what it can see in
  Canvas; a check-in counts as due from a week before, and its mentor sees
  it on Home until it's ticked.

### Over the years

An **Over the years** tab counts students who joined or left partway through
each year, by grade and reason (staff aren't counted). Starting a checklist asks
why (optional, from a short list), and the reason can be set or changed on the
checklist later. The grade comes from the student's class year when Insights
knows it.

## School-year runbook

**School-year runbook** (in the Admin menu) is the list of jobs that come
round every year: what, the date in the school year, who owns it, how many
days ahead to start reminding, and a link to where in Insights it's done.
Insights admins keep it; **Start with the usual ones** adds the jobs Insights
itself needs each year (the year ribbon's dates, Courses & rosters, rollover,
course setup, accommodations rounds, advisees, report card readiness, end of
term, the course request window, the Scheduler, course evaluations, the
graduation audit, former students), then admins give each an owner.

Owners see a duty on Home as it comes due (and when it's overdue), in their
summary email, and as a small mark under its week on the year ribbon (admins
see every duty there). **Done** marks it done for this school year only, so
the same list carries over to the next year by itself. A duty added after
its date this year starts next year, so starting mid-year doesn't make
everything before today overdue. Duties no longer needed are **put away**
and can be brought back.

## Hand over work

**Hand over work** (in the Admin menu, for Insights admins and the people
who handle Arrivals and exits) is for when a colleague leaves or changes
roles. Choose who it's from and who it goes to, and Insights lists what it
has the first person down for, ticked:

* advisees, and the Settings areas and lists they're named on;
* academic support plans they advise or were asked for input on;
* work recovery plans and planned absences still waiting on their classes,
  and upcoming accommodated tests in their classes;
* open asks from the support meeting, and runbook duties;
* letter requests (unticked: a letter is personal, so move one only if the
  student agrees);
* their current Canvas courses: the new person is added as a teacher in each
  section the old one teaches, as the signed-in person (a Canvas admin role
  is needed). **Also make their enrollment inactive** keeps everything and
  can be switched back.

**Move** applies the ticked ones and keeps a record (Earlier handovers).
**Undo** puts everything back, except anything changed since the handover,
which it leaves as it is and names. Nothing is deleted. A link can name who's
handing over: `/handover?from=<Canvas user id>&name=<name>`.

## Accounts check

**Accounts check** (in the Admin menu, for Insights admins) compares
Blackbaud's people (current students, and staff in the roles named on the
page, such as Faculty and Staff) with their Canvas accounts and, once set
up, their Google Workspace accounts. It lists who has no Canvas account, no
Google account or a suspended Google account, and the Canvas accounts made
from the school's records (with an SIS ID) or active Google accounts for
people Blackbaud doesn't list, often people who have left. Filter by what to
look at and by Google organizational unit. People are matched by email, and
students also by the Blackbaud ID Canvas keeps as their SIS ID. It only
reports: accounts are changed in Canvas, Google Admin or Patronum, or from
[Account changes](#account-changes).

Canvas is read as the signed-in admin. For Google, an Insights admin names a
Workspace admin to read as, and a Google Workspace super admin gives the
service account domain-wide delegation for one read-only scope,
`https://www.googleapis.com/auth/admin.directory.user.readonly` (the page
shows the steps). The last check is kept; **Check again** reads afresh.

## Admin tools

A second item in Canvas's left-hand menu, **Admin tools** (a sliders icon),
for the work only admins do: **Account changes**, **New students from
Ravenna** and **Data retention**, each with where it stands from its last
check (changes ready, students to add, parts of the policy to act on, or a
stop the accounts job made), plus links to the accounts check, the history
of changes and Settings. A warning shows when the accounts job's last run
didn't finish. The page reads only what Insights stored, so it opens at once.

Two locks decide who gets in. Canvas shows the item only to people with an
account admin role (its `visibility` is `admins`; a school that wants it
for someone without full admin rights can give them a custom account role
with no permissions ticked). Insights then opens it only for its own admins
(Settings → Who handles what, or `INSIGHTS_ADMINS`; until anyone is named,
any Canvas admin), and for the people on the **New students from Ravenna**
list, who see just that tool. Anyone else is told who to ask. Everyone's
access is checked again on every click, so taking someone off a list works
straight away. The item appears once the LTI developer key has been saved
again with the new configuration (docs/SETUP.md, the LTI key, step 4).

## Account changes

**Account changes** (in the Admin menu, for Insights admins) makes the
accounts the accounts check finds missing, and closes the ones of people who
have left, so start-of-year, end-of-year and mid-year account work is a list
Insights mostly does itself. Blackbaud (or Veracross) is the list of who
should have accounts; each **Check** compares it with Google Workspace (and
JumpCloud, for schools whose staff accounts start there) and plans:

* **Joining:** a Google account (JumpCloud for staff, if it's on) made with
  the school's email pattern (`{first}.{last}{yy}@{domain}`, only for people
  Blackbaud has no email for) in the organizational unit the school's rules
  give (`/Students/{year}`, `/Staff`), and the groups they give (every
  student's, a class-year group, every staff member's); the new email written
  back to the person's Blackbaud record; a line in the door-access and
  sign-in lists. An account already there under the pattern with the
  person's name is theirs, not a reason to make another. From August 1 (a
  setting), next year's new students count as joining while they're still
  candidates in Blackbaud, so their accounts are ready before the first day:
  the ones Ravenna says are coming once they're found in Blackbaud, or,
  without Ravenna, candidates with the school's enrolled status. A family's
  email in Blackbaud is never used as theirs. A student's Google account is
  made with their Blackbaud student ID as its Employee ID.
* **Returning:** in the records again with a suspended account: turned back on
  (staff in JumpCloud are turned back on there, and Google follows).
* **Leaving:** in the records before and not now, or past a temporary staff
  member's end date: after the school's grace days, the account suspended
  (never deleted here), moved to a former unit if the school names one, taken
  out of the school's groups; a line in the lists. A hold keeps someone's
  account open until a date. Staff in JumpCloud are suspended there, and
  JumpCloud's Google Workspace integration suspends their Google account, so
  Insights doesn't suspend it in Google as well.

**Graduates** (students who leave in their class year) can move to an
alumni unit after the grace days and be suspended later (or kept), when the
school names one. Arrivals & exits starts an exit checklist for the whole
graduating class at once (reason Graduated), and every leaver's checklist
follows their Google account, Drive handover and door access from here.

The rest of an account manager is planned and made the same way, each part
switched on in Setup: **signatures** designed on Admin → Email signatures
(below) or from Setup's simple template (filled in from Google's directory,
escaped, set as the person on every address they send as, only when they
differ), **school calendars** added to each person's
list, a **shared drive for each class** in Blackbaud this year (teachers
manage it, students in the role chosen; members added, never removed), a
leaver's **Drive files handed** to an account the school names after the
grace days, and **door access in UniFi Access** through its API (a user with
the school's access policies for each person; turned off after the grace
days; reached through an address such as a Cloudflare Tunnel), which
replaces the door-access list.

**Sign-in** (Records, for admins and the people they name) compares
Blackbaud and Sign In App each school day: the students enrolled and not
absent in Blackbaud (excuse types an admin picks, or words with exclusions
checked first), against those who signed in at the school's site, by grade,
and the staff group against its sign-ins. Students are matched by an admin's
own match, then email, then a name only one Sign In App entry has, never a
guess between two. Each day is kept per person for the school year, giving
each person's history and a trend line. Students count as not regularly
signing in by the school's rules: days missed in a row, or below a share of
recent days, with absent days not counting. The `insights-signin` job posts
the grade-by-grade summary to a Slack channel at a set time, and tells the
people named for Sign-in once per stretch about a student who starts not
signing in regularly. It looks again in the evening.

**Class calendars** (Admin, for admins and the people they name) keeps every
teacher's and student's classes, activities and advisory from Blackbaud in
their own Google Calendar, colour-coded (rules by block, title or course code
first, with the school's own colours as custom event labels; otherwise a
colour picked from the course's name), as them through the web app's
`calendar.events` delegation. A class that meets at the same time and room
through a month is one event with the other days as RDATEs (rotating schedules
work), or one event per meeting if the school prefers. Blackbaud is read one
day and one offering type a request, and checked against the rosters and the
Academic Master Schedule: meetings it left out are added back, and data that
doesn't add up stops the run before Google is touched (or is noted, if the
school prefers); a Blackbaud with no meetings at all never empties calendars.
Free-time words (lunch, clubs) and students' classes don't block free/busy.
It can replace the events the school's earlier sync script made. The `insights-calendars`
job runs each night (or each Monday) and lists every calendar, putting in what
changed and back what was deleted or edited; **Check for changes now** only calls
Google for people whose classes changed (each person's events are fingerprinted).
It works many calendars at once, optionally split across Cloud Run tasks, on the
server: the page shows a run's progress, each person is saved as they finish, and
whoever started it is notified when it's done (the people named, if a scheduled run
goes wrong). It only
touches its own events (marked as Insights', with ids made from the person and
the class), never months before this one, and reads Blackbaud only. Admins can
preview and try it on one person, start a run, and take it all out again; the
setup check watches the job.

**Running now** (the top bar, next to the bell) lists long work going on the server with how far it
has got: schedule builds (in the `insights-tasks` job, stage by stage), course copies and Drive handovers
(Insights asks Canvas and Google how they're going), and class calendar runs. People see their own; admins see
everything running. Whoever started each hears when it's done.

**Email signatures** (Admin, for admins and the people they name) replaces a
signature service like Signature Satori: templates made of blocks (lines of
text with fields from Google's directory, an optional bold label, link and
colour; an image; each person's photo, cropped in the browser and kept round
with clear corners; links or social icons; a divider or space; the current
campaign's banner; or pasted HTML, cleaned to an allowlist of tags,
attributes and styles when it's saved), one under another or side by side
in two columns with a line between, each for staff or
students and optionally some Google units or departments, the first that fits
winning; campaigns (a banner and link between two dates, in chosen
templates); fields people fill in themselves on Your settings, where they see
their own signature; and images (PNG, JPEG or GIF under 300 KB) served from a
public address that runs nothing. Previews are the server's rendering in a
sandboxed frame. Account changes sets them in Gmail.

Canvas accounts and classes are made by [Courses &
rosters](BLACKBAUD.md), and a leaver's classes are made inactive from
[Arrivals & exits](#arrivals--exits); the plan links to both.

Each change is made by ticking it and **Make changes**, or each kind can be
left to the **accounts job** ([SETUP.md](SETUP.md#the-accounts-job)) to do
each night. Automatic changes stop if the records suddenly list far fewer
people than last time, never suspend more than the school's nightly limit,
only suspend people Insights saw in the records before, never touch the
addresses on the never-touch list, and only suspend or move accounts in the
units the school manages. Writing an email to Blackbaud uses the admin's own
Blackbaud sign-in, so it's never automatic; Insights reads it back, and if
Blackbaud didn't keep it, the **Blackbaud emails** file (`user_id,
firstname, lastname, email`) does the same through Blackbaud's import.
Door access and the sign-in app take a file of who joined and who left:
download, import there, **Mark done**.

New accounts' first passwords are shown once to the admin who made them
(changed at first sign-in) and never stored. Stored: the settings, the last
plan (names, emails, what's planned), and for each person seen in the
records their name, email, kind, class year, when they were first and last
seen, when they went missing, an end date or hold, and when Insights
suspended them. Every change is in [Changes in Canvas and
Blackbaud](#changes-in-canvas-and-blackbaud); the admins (and whoever last
saved the setup) get a notice when the job made changes or something waits
for a person. Google needs three more scopes on the same domain-wide
delegation as the accounts check: `admin.directory.user`,
`admin.directory.group.member` and the read-only one it has.

## New students from Ravenna

**New students from Ravenna** (in the Records menu, for Insights admins and
the people named for it in Settings → Who handles what) reads the students
Ravenna ADMIT says are enrolling (and their households), compares them with
Blackbaud's students and this year's candidates, and lists each as **not in
Blackbaud yet**, **in Blackbaud**, **same name in Blackbaud, other ID** or
**was coming, isn't now**. For the new ones it makes the files Blackbaud's
import takes (Core → Import): candidates, parents, relationships (student
and parent), spouses (two parents in one household, in Relationships'
columns), candidate roles, decisions and sending schools, in the columns
those imports use (parents already in Blackbaud, a brother's or sister's
found by email and name, aren't added again: relationships use their IDs),
with
the school's choices (the ID pattern, `{student_id}` and `{host_id}{n}` for
parents, or IDs Insights generates and keeps: class year, start year and a
number from 101, like 292103, the same as host and student ID; the enrolling year's label; level, checklist, status, decision and
relationship words; how grades and dates are written).

It reads only what the files need from Ravenna: names, grade, decision and
its date, current school, gender and birthdate, and households' names and
contact details, never race, ethnicity, test scores, financial aid or
answers to forms. Nothing is changed in Ravenna or Blackbaud. The files are
made from Ravenna when they're downloaded and never kept; the last check
keeps each student's Ravenna ID, name, grade, Blackbaud ID and what was
found. The accounts job checks each night and tells the admins and the
named people when someone new is ready to import or someone who was coming
has withdrawn. An Insights admin pastes a Ravenna API key (Ravenna → Setup →
API tokens); it's sealed before it's stored.

The people who handle [Arrivals & exits](#arrivals--exits) can start a
**joining checklist** for each new student from here, in two steps (choose
the students, then their first day). The checklist has a **records from
their last school** step naming it (read from Ravenna when the checklist is
started, and kept on the checklist only), and no work-recovery step, since
they start with everyone else. If Ravenna stops listing someone as
enrolling, their checklist turns into what to undo (their Blackbaud record,
the Google suspension Account changes schedules, their Canvas enrollments)
rather than being closed for them, and turns back if Ravenna lists them
again. Its **In Blackbaud** step ticks itself at the first check after
they're imported, **Google account** once [Account
changes](#account-changes) has made it, **Canvas account** once it's made
here, and **An advisor** once they're placed in the [advisory
planner](#advisory-planner). **Joining, step by step** shows every coming
student in one row across those steps, and Insights admins make their
Canvas accounts from it (as themselves, after a confirm; login the school
email, SIS ID the Blackbaud ID), once their Google account is there. [Looking ahead](#looking-ahead) counts the students
Ravenna expects in their own grades for the year Ravenna is set up for,
unless someone types a number there instead.

## Data retention

**Data retention** (in the Admin menu, for Insights admins) has three parts.

* **The policy:** a few rules, each on or off with a number of days (former
  people's Google accounts, accounts nobody uses, Insights' records about
  former students, planned absences and bookings, Insights' history of
  changes), written out as paragraphs the school can adopt, with a yearly
  review of what Insights can't see (Slack, last years' Canvas courses,
  Blackbaud's former families, Ravenna's applicants who didn't enroll,
  email retention and holds, backups, paper). The starting numbers are
  common practice, not legal advice; the page says to check them against
  state rules and the school's insurer and auditor.
* **The check:** suspended Google accounts past the rule (from when
  Insights suspended them, or judged by their last sign-in), active accounts
  nobody has used, active accounts for people the records no longer list,
  former students' records in Insights, how long requests are kept, and
  history entries past the rule. Only accounts in the units Account changes
  manages.
* **Actions,** each chosen by an admin and never automatic: hand a former
  account's Drive files to someone (Google's data transfer, one more scope:
  `admin.datatransfer`); delete accounts past the rule, only after their
  files are handed on (or the admin says none need to be) and the number of
  accounts is typed to confirm (Google can restore a deleted account for 20
  days); suspend unused accounts; delete old history entries; and, for
  former students, the existing download-then-delete in Settings → Former
  students.

The accounts job runs the check (it only reads) and tells the admins when
something newly needs acting on.

## Changes in Canvas and Blackbaud

**Changes in Canvas and Blackbaud** (in the Admin menu, for Insights
admins) lists every change Insights made outside itself, in one place: when,
what (in plain words where Insights knows them), who made it, and the part of
Insights it came from, linked to that part's page, where its own record and
any undo are. Changes are recorded where Insights makes them, once Canvas or
Blackbaud has accepted them, so none are missed; changes made by the nightly
job say so. Messages sent through Canvas's inbox aren't listed (they're in
each person's notification bell).

## Docket: team tasks for faculty and staff

Projects, tasks and who's doing what, for the work around teaching. Off until
an Insights admin turns it on, only for faculty and staff, and kept in a
database of its own. **Add to Docket** on the runbook, rollover, course setup, handover and catalog pages
makes a task that links back, and several runbook duties can become one project. Docket's notices are in the
bell, its tasks in Find, on Home and in calendar links, its open tasks move in a handover, and the school's
breaks and exam weeks show on its calendar. **Templates** start the year's recurring work (safety drills,
the Blackbaud rollover, vendors, devices, the network, accounts, staff joining and leaving) as a project with
dates and people filled in, and a school can save its own. **Ask a team** lets anyone on staff ask another
team for something with that team's forms, and follow it without seeing the rest of the project; a task can
wait for one person's **approval** before it's done. **Tasks from meeting notes** finds the action items
in pasted notes, with who and when, to check and add in one go. [DOCKET.md](DOCKET.md) covers all of it.

## Guides on involved pages

A step-by-step panel walks someone through a page's workflow the first time
they open it: the Scheduler (setup to export, and drafts), writing a Scope &
sequence course page, exploring the curriculum, and starting an academic
support or work recovery plan. Students get their own, the first time they
do each thing: planning next year on the 4-year plan, each request form (an
absence, a test booking, a schedule change), and their part of a work
recovery or academic support plan, each ending on what happens after they
send. Staff opening those pages don't get the students' guides. Each step can open the right view, outlines
the button or field it's about, and moves on by itself once that's done.
**Guide** at the top of each of these pages starts any of its guides again,
and turns guides on or off. **×** on a guide stops it for good (it won't
start by itself again); **Don't start guides by themselves**, under every
guide, turns them all off, saying where to turn them back on: **Your
settings → Guides** (with **Show every guide again**). The choice and the guides each person has finished are
kept with their other preferences (`people_prefs`), so they follow them to
any device; where they are in a guide is kept for the browser tab.

Jobs done rarely and in order go a step at a time on the page itself instead:
Courses & rosters (compare, choose, make the changes, tell teachers), End of
term, copying content into next year's courses, starting an arrivals or exits
checklist, and clearing former students' records. Each step has its own
address, so Back and refresh work; a step can't be skipped to before the ones
it needs; and the last step shows a summary before anything changes.
Getting started works the same way across Settings: **Start** opens each
step's page with a bar at the foot to mark it done and open the next.

## Messages and emails

Insights sends Canvas inbox messages from the person who did something (a
student planning an absence, a coordinator starting a recovery plan), and
a daily summary email for staff (sent by the nightly job; see
[SETUP.md](SETUP.md#nightly-job-reminders-clean-up-and-dashboards)). Under Settings → Messages and links → **Messages and emails**:

- **Messages and calendar invites to students** are off until you turn them
  on, so you can roll Insights out to staff first. Students still see every
  decision on their own pages.
- **First asks** to teachers go out right away as one Canvas message per
  teacher, naming all their classes involved. Or leave them to the next
  summary email, for fewer messages (only while the summary is on).
  Updates, cancellations and a coordinator's Remind button always go right
  away.

**Slack.** An Insights admin can connect the school's Slack workspace under
Settings → Messages and links → **Slack**: make a Slack app from the manifest
Insights shows (it asks only to send messages and to look people up by
email), install it, and paste its bot token (kept encrypted). Then staff get
what reaches their notification bell as a direct message from the app too.
Each person chooses on Your settings: **Slack and email** (the default),
**Slack instead of email** (email only when Slack can't reach them), or **No
Slack**. People are found in Slack by the email Canvas has for them; someone
not found is told on Your settings and keeps getting email. Students are
never sent Slack messages. If Slack stops accepting the token (the app was
removed), Settings says so and messages go by email until it's connected
again.

Teachers can also set Canvas's own notification preferences for
conversation messages (right away, daily, weekly) under Account →
Notifications in Canvas.

In a school profile, the same live under `[notifications]`: `students`,
`first_notice` ("now" or "digest") and `teacher_summary`.

## Requests: test accommodations and planned absences

Everyone opens **Requests** from the Insights menu. (Insights opens on Home
from Canvas's left-hand menu.)

- **Students** book accommodations for an in-class summative (the list on
  Settings → Requests) at one of the standard start
  times, with the notice set on Settings → Requests (24 hours by default). Split accommodations (double time) book two
  sittings. If no standard time works, the request goes to the teacher, who
  sets a time. Each booking sends a Google Calendar invite, if invites are set
  up (SETUP.md, Optional extras), to the course's teachers, and to the student
  once messages to students are on; cancelling cancels the invite.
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
  notification settings (see [Messages and emails](#messages-and-emails)).
- Stored in `absences` and `bookings`; how long they're kept is set on
  Settings → Requests.

## Student support

Student support is a school-wide page: every
student in every current course, with the same support flags as the course
view, combined across courses. Each student opens to a page with their grade,
flags, missing work and recent teacher comments in each course, linked to the
course and to SpeedGrader.

- It's in the Insights menu (under Support) for Canvas account admins. There's no separate access list: it reads
  Canvas as the signed-in person, so each person sees only the courses their
  Canvas role can read.
- To see the whole school, a person's account role must be able to list the
  account's courses and read grades and submissions (read-only course access
  is enough). Courses they can't read are listed as skipped.
- It reads every current course (published, with students, in a term whose
  dates cover today; never the Default Term or other undated terms), ten at a
  time, each in three lanes at once (who's in it, its assignments, its
  submissions). The page shows how far the read has got, and Home starts it
  for the people who can open Student support. It's then kept in memory per
  person: used as it is for ten minutes, and for up to an hour shown straight
  away while a new read runs. Each person stays on the same server instance
  (session affinity), where their read is. Refresh reads Canvas again.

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

## Support meetings: the student support team's agenda

**Support meetings** (in the Support menu, for the people who keep Student
support or Academic support, and Insights admins) builds the weekly agenda
from what Insights already keeps, without reading Canvas:

* attendance lines students reached in the last week (Class attendance);
* academic support plans with a check-in due, and plans started since the
  last meeting;
* work recovery plans started since the last meeting;
* accommodations (differentiation tags) a student gained since the last
  meeting, from the last read of Student support;
* students two or more teachers raised academic or behavioral concerns
  about in Blackbaud official notes in the last two weeks (see below);
* students a team member added by hand, with why (on the page, or **Add to
  the support meeting** on a student's profile), and anyone not reached last
  time.

**Start the meeting** to work through it: write down what was decided for
each student (saved as you type), tick them off as discussed, and **ask
someone to do something**: the student's advisor and teachers are offered
first, or anyone who has opened Insights. The ask goes on that person's
Home and is sent to them like any notice; they mark it done, optionally with
what they did, and whoever asked hears. **Close the meeting** to keep it with
its decisions and asks (Earlier meetings); students not discussed come back
on the next agenda. Meeting notes are only shown to the team; the person
asked sees their ask and the student's name.

### Official notes from Blackbaud

A read-only pilot: official notes are still written, and kudos still sent to
families, in Blackbaud. The support team chooses the Blackbaud advanced list
with official notes (at the bottom of Support meetings); Insights finds its
columns (student, author, date, note type, subject, text), and the team sorts
Blackbaud's note types into academic concerns, behavior, learning support and
kudos, or leaves a type out. Medical notes are always left out: never shown,
never counted.

Notes since the last meeting show beside each student on the agenda, and a
student's notes show on their profile (a Notes row on Term at a glance, and
a list). Who sees which: the support team all of them; the student's advisor
academic, behavior, learning support and kudos; the student's current
teachers academic, behavior and kudos. Note text is never stored: it's read
from Blackbaud when someone looks (Blackbaud reads are cached for ten
minutes). Insights keeps only the date and author of each academic or
behavioral concern from the last month, so it can add a student to the
agenda when two or more teachers raise concerns within two weeks.

## Patterns

**Patterns** (in the Support menu, for the student support team) has four
views:

* **Who's changing:** students whose last two weeks differ most from the
  four before: a falling (or rising) running grade, weaker (or stronger)
  graded work, more (or no) missing work, an attendance line reached,
  concerns in official notes. **Slipping** and **Turning a corner**, ranked
  by how much changed, with the reasons and an eight-week grade line. It
  isn't a prediction or a risk score.
* **Did the support work?** Each academic support plan, work recovery plan
  and student discussed at a support meeting in the last twenty weeks,
  compared with the four weeks before it: missing work a week and graded
  work, by kind of support (how many did better, and the median change), and
  each one. Students are usually picked at their hardest moment, so some
  would improve anyway; the page says so.
* **Courses and support:** how often each course (across its sections)
  comes up in work recovery, academic support and attendance lines, per ten
  students, with accommodated tests alongside. About courses, never teachers.
* **Accommodations used:** students whose differentiation tags give them
  test accommodations (Settings → Requests) who had two or more summatives in
  the last twelve weeks but booked none, or booked with under two days'
  notice.

The first two need the same Canvas access as Student support and use the same
read of every current course (one read serves both pages): each student's
weeks are worked out from it in memory and never kept, like every grade in
Insights. The last two come from what Insights already keeps.

## Accommodations at the start of term

The people who keep Student support choose which Canvas differentiation tags
are accommodations (on **Accommodations**, in the Support menu) and **start
a round** ("Second semester", with an optional date). Each teacher with a
student holding one of those tags is told, and Home asks them to read their
classes: each class's students and their accommodations, ticked as read one
class at a time. If a class's accommodations change afterwards (a student
joins with one, or gains one), that class asks to be read again. The support
team sees who has read what, can **Remind them**, and ends the round when
it's done. Who holds which tag comes from the last read of Student support;
who's in each class from the Test & project calendar's last read of Canvas.
Teachers see only their own classes. Nothing is written to Canvas.

## Class attendance: absences by class, with lines that alert advisors

Under Support → **Class attendance**, for Insights admins, the people named
for **Attendance alerts** on Settings → Who handles what (often the dean of
students, counselors and student support), and advisors (their advisees).
Needs Blackbaud connected and an advanced list of absences and tardies by
class (see BLACKBAUD.md).

* **Each student's attendance in each class** this school year: absences,
  excused absences, tardies, how many in the last two weeks, and the latest
  date. On the Students tab (filter by line, class year, advisees, or find a
  student or class), on each student's own view, and on their profile
  (**Class attendance**: admins, the Attendance alerts people and the advisor
  see every class; a teacher sees their own classes when the list has the
  teacher's email).
* **Lines.** A watch line and an alert line, counted in absences in one
  class: the school's, each term's (full-year terms start at twice the
  school's, since those classes meet about twice as often), and any class's
  own (a lab that meets daily). Excused absences count or not, and every few
  tardies count as one absence. What each attendance type counts as (an
  absence, an excused absence, a tardy, or not counted, like field trips) is
  guessed from its name and can be changed. Changing the lines counts
  everyone again at once, without reading Blackbaud.
* **Alerts.** When a student reaches a line in a class, it shows on Home for
  their advisor (each advisee) and for the Attendance alerts people (how many
  students this week), and goes in the daily summary email under **Class
  attendance**. A student is flagged once per line; reaching the alert line
  later is new again.
* **Reading.** The nightly job never gets Blackbaud's secrets, so the list is
  read by the app: at most every four hours, when someone who uses this opens
  Home or Class attendance, or with **Read now**. Kept (`class_attendance`):
  per student and class, the counts, the latest date, the lines, and when each
  line was reached; not the days, excuse types or comments. Students not in
  the list are removed at the next read.

## Students: one student at a glance

**Students** (in the menu for staff) lists the students someone works with
and opens a profile for each: current classes, advisor, and a card for each
part of Insights that's switched on. The cards come from what Insights
keeps, so they open at once.

**Term at a glance**, at the top of a profile, lines up the term's weeks:
planned absences (days off), work due each week that's now missing, the
student's running grade (a line) and each week's own graded work (dots, red
below the school's low-grade line), and when support plans started or had a
check-in. Point at a week, or use the arrow keys, for its details, including
which courses the missing work is in; **Show as a table** has the same
numbers. Grades and missing work are read from Canvas as the person looking,
each time, so Canvas decides which courses they see (a course they can't read
says so); Insights keeps none of it. The running grade averages each course's
percentage of graded work so far, which is close to Canvas's grade but doesn't
weight assignment groups. Up to the last 20 weeks are shown, from the start of
the student's current Canvas terms.

With Blackbaud connected, **Now** says where the student is from today's
class times: in which class (block, room and teacher) until when, between
classes and where next, or done for the day.

Staff who can open profiles can also go straight to a student from **Find**
(Ctrl+K) on any page; it searches the same list.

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

## Academic support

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
- **Teachers.** The student's current teachers read the whole plan (never the
  family log or the team's notes on causes) under **Your students**. When the
  team asks for input on their class, they answer it there. Turn this off on
  Settings → Academic support, and a teacher sees only the input box, and
  only when asked.
- **Quick notes.** Teachers, the advisor and the team add a note in one click
  ("Came to office hours", "Missed office hours or a meeting", "Caught up on
  work", "A concern") with an optional detail, or a plain note. The student
  doesn't see them.
- **Check-ins.** The team or the advisor adds a note and, by default, a fresh
  Canvas snapshot, so the trend in late and missing work shows at a glance.
- **Times.** The team sets check-ins, office hours or tutoring for a day and
  time, once or weekly, with whom and where. Each goes on the student's
  Canvas Calendar once the plan is shared (with the team member's Canvas
  sign-in if Canvas allows, otherwise the student's own the next time they
  open Insights), and is a Google Calendar invite where that's set up. The
  event never says it's a support plan.
- **Who sees what.** The student's advisor (from Settings → 4-year plan →
  Advisees) reads the plan, ticks their own steps and checks in. A new plan
  is hidden from the student until the team chooses **Share with the
  student**, usually after the meeting. Then the student sees the reasons,
  steps, procedures with when and where, their times, and the late and
  missing counts at each check-in with any note written for them; they write
  a reflection and tick their steps. Check-in notes, causes and contact with
  the family stay with the team.

Stored in `eap_cases`.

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
* **Requirements.** Start from the defaults (a typical set: English
  4, language 2 with one credit at level 3 or higher, math 3, science 3 with
  two lab credits, history 3, art 1, health ½, PE 1½, interdisciplinary 1,
  electives 5; 10 service hours a year; 30 PE hours is half a credit), then
  change them on the planner's **Setup** tab. Credit beyond a requirement
  counts as electives.
* **Academic core.** Requirements ticked **Academic core** on Setup (by
  default English, language, math, science and history) come first on every
  plan: in each year, in Graduation requirements and in the next-year view.
  Everything else (art, PE, health, interdisciplinary, electives) shows
  below a line, with service hours.
* **Courses taken before joining.** Tick **Before joining** on a course in the
  Setup course list (Algebra 1, say) for a course students take before they
  come that the school doesn't give credit for. It's never offered to plan,
  and everyone counts as having taken it, so the course after it shows as
  the next step. It earns no credit.
* **Subjects from course codes.** By default E, L (the digit is the level),
  M, S (lab), SHW or W, H, A or AD, ID; anything else is an elective. Change
  the patterns on the planner's Setup tab to match your codes. A course on the
  Setup course list overrides this, and one course for one student can be
  corrected on their plan.
* **Class year** comes from the school email (by default `name28@` is the
  class of 2028; the pattern is on the Setup tab) unless it's set on the
  student's plan.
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

### Looking ahead

For the people who keep the planner (and admins), a **Looking ahead** tab
works out next year's and the year after's sections and teachers from what
students have planned. For each year it counts the current students who will
still be enrolled, plus the new students you expect: those [New students
from Ravenna](#new-students-from-ravenna) lists for that year, each in their
own grade, or a number entered on the tab (counted in grade 9) instead. Students who haven't planned that year yet, and the new students,
are counted the way planned students in their grade chose; if no one in a grade
has planned, the tab says so. Sections come from the course's size in that
year's Scheduler setup, or a size set here; a department's teachers' worth is its
sections over the sections a teacher takes. Below that, by class year: how many
students' plans leave a graduation requirement short, and which. An estimate to
start from, not a schedule; nothing is changed.

## Scheduler

Builds next year's master schedule from what students asked for: which
block each section meets in, who teaches it, which students sit in it, who
supervises study hall, and which room each section uses, all weighed at
once. It's for the people who build the schedule (often the Academic Dean),
and it exports files your student information system imports. Your SIS's
own scheduler can still do the final steps; this gives it a schedule to
start from, or replaces it.

* **Who sees what.** Only the people named for **Scheduler** on the Settings
  page, and Insights admins. Nobody else sees the page, and nothing is sent
  to students, families or teachers.
* **Setting up a year.** Start by copying an earlier year's setup, or from
  this year's courses in Insights (each Canvas course in the scope &
  sequence is a section, its teachers the teachers, plus anything on the
  4-year planner's course list still offered). Then adjust:
  * **Blocks** in the rotation, with a day name (A and B days, say).
  * **Rooms** with their seats, features a course can need (like *lab*),
    and blocks they're not available.
  * **Teachers**: the most sections they teach, the most in a day, blocks
    they can't teach (part-time, another role), blocks they'd like free
    (kept free when it costs students nothing, for a later start, say) and
    a home room their sections go in when they can.
  * **Courses**: sections (and *up to*, so the scheduler opens more if
    requests need them), seats, a smallest size, full year or a semester,
    who can teach it, blocks it must or should meet in (Chemistry best in
    blocks 1 and 4 so labs don't need resetting, say), a room feature or
    particular rooms it needs, and its code in your SIS if that differs.
  * **Rules** between courses: never in the same block (two courses most
    of the same students take) or always together (a pair of semester
    courses taught as one block).
  * **Study hall and other supervision**: how many people a block, who can
    do it, the most blocks a person, and a room kept for it.
* **Students and requests.** **Bring in 4-year plans** turns each student's
  plan for the year into requests (approved plans by default; sent plans and
  drafts can count too, on Rules & study hall). Courses in the academic core
  (as the planner marks it) come in as required; the rest as electives, which
  give way first if not everything fits. A CSV exported from your SIS
  adds **incoming students** who aren't in Canvas yet, or **course
  requests** made there (a row per request, with alternate and priority
  columns if it has them); columns are found by their names. Students can be
  added and edited by hand, with alternates in order, blocks they can't be
  in class (an internship, a late start), and whether a request is required.
  Each grade's **usual courses** fill in incoming students who haven't
  chosen yet.
* **Building.** The schedule is a mixed-integer program solved by HiGHS: no
  student is in two places, no teacher teaches two sections at once or when
  they're away, sections fit their rooms and seats, and supervision is
  covered. Within that it meets as many requests as it can (required ones
  first; older students first, unless switched off), uses alternates only
  when it must, keeps sections of a course in different blocks and sizes
  even, and keeps teachers' preferred blocks free. A build takes up to 90
  seconds (60 by default). For most schools it finds the best schedule and
  says so; with many students asking for different things it improves the
  schedule a part at a time for the whole time allowed.
* **Builds.** Each is kept (the newest 30, and the one chosen) to compare:
  share of requests met, students who got everything, required requests not
  met, and the master grid by teacher and by room, every student's schedule,
  and each request not met with why (which of the student's courses meets in
  the blocks it does, or that it was full). **Pin these sections** keeps a
  build's blocks, teachers and rooms for the next build, so part of a
  schedule can be fixed while the rest is reworked. Settings that make a
  schedule impossible are named before building.
* **Adjusting a build by hand.** A build can be changed without building
  again. On **By teacher**, drag a section to another block in its
  teacher's row; on **Sections**, drag students to another section of the
  same course (click several to move them together). While dragging, every
  place it could go says whether it can take it: blocks the course can't
  meet in, where the teacher is teaching, away or supervising, and students
  who'd have two classes at once are refused, with the reason; a section
  over its seats or below its smallest size is allowed and said. A section
  moved to a block where a few of its students have another class goes, and
  those students come out of it (named, and counted while dragging). The
  same moves are in the side panel without dragging: open a section to move
  it to another block or move any of its students, or a student to see
  their schedule and requests not met (with why) and put them into a
  section from there; **Not met** has the same for each request. Each move
  is checked again by Insights against the setup the build was made from,
  saved at once, and can be undone (**Undo**, or Ctrl Z; Ctrl Shift Z to
  redo). The figures say what the changes did since the build, and **Hand
  changes** lists each with who made it and when. Exports, pinning,
  comparing and the 4-year plan check use the build as it is now.
* **Checking a plan.** On any 4-year plan, including sample plans for
  families, advisors see **Does the 2027-28 plan fit the schedule?** once a
  schedule has been built for that year. It uses the chosen build (or the
  newest) and finds a section of each planned course with a seat, none at
  once, academic core first. For a course that can't fit, it says why (full,
  or which course meets then) and which courses in the same subject would fit
  instead, never a step back down a sequence. Students don't see it.
* **Exports** (CSV): sections, student enrollments (a row a term for
  full-year courses) and a master grid from a build; every student's course
  requests at any time. Column names start from the SIS import templates
  (`section_identifier`, `host_id`, `school_year_label`, …) and are changed on
  the **Export** tab to match your school's import, with fixed values where
  the import needs them.
* **Versions.** Every save keeps a version of the year's setup and students
  (one person's changes within ten minutes are one version). The
  **Versions** tab shows them on a **timeline**: the main schedule on the top
  line, each draft on a line of its own branching from where it started and
  joining back where it was merged, and each build as a small square on the
  version it was built from (green when chosen). Any version can be compared
  with now or **restored**; restoring keeps what was there as a version too,
  so nothing is lost. The newest 60 versions of each year and draft are kept,
  plus any a build or a draft starts from.
* **Drafts.** **Make a draft** copies the year (as it is, or an earlier
  version) under a name ("Chem in Block 3"). While working in a draft, a
  purple bar says so, and everything in the Scheduler (setup, students,
  builds, exports) uses the draft; the main schedule isn't touched. A few
  people can each keep a draft. Builds made in a draft never count for the
  4-year plan check. Drafts are set aside or reopened, never deleted.
* **Compare.** Any two of: the main schedule, a draft, a saved version or a
  build (pick from the menus, or click two points on the timeline). It lists
  what's different in the setup and students, field by field. For two
  builds it also shows the totals side by side, the master grid with moved
  sections marked, each section whose block, teacher or room changed
  (sections are matched by course, block and teacher, since builds number
  them by block), and the students whose schedule changed.
* **Merge.** **Merge into main** lists everything the draft changed since it
  was made, to tick. If the main schedule changed the same thing meanwhile,
  that's a conflict: both changes are shown and the main schedule's stays
  unless the draft's is ticked. Merging saves a new version of the main
  schedule (the one before is kept, so a merge can be undone by restoring),
  tidies anything that points at something removed, and marks the draft
  merged unless it's kept open.
* **What's stored.** Firestore collections `scheduler` (each year's setup,
  and each draft's under `<year>~<draft>`), `scheduler_students` (each
  year's and draft's students, their SIS IDs, grades and requests),
  `scheduler_runs` (builds, with the version each came from, any hand
  changes with who made them, and the build's figures before them),
  `scheduler_versions` (saved versions, in full), `scheduler_heads` and
  `scheduler_drafts`. Nothing about grades.

## Blackbaud: courses, rosters and attendance

Optional; set up step by step on **Blackbaud → Setup** (Insights admins), or
see [BLACKBAUD.md](BLACKBAUD.md). Name the people who keep Canvas's courses
in step (often the registrar) on **Settings → Courses & rosters**; they need
a Canvas admin role, since changes are made with their own Canvas sign-in.

* **Class times.** Home's day sheet and students' profiles use the next two
  weeks of class meetings (times, blocks and rooms) from Blackbaud's
  schedule, read with the school's connection at most every six hours.
  Nothing is written to Blackbaud.
* **Courses & rosters.** **Compare** reads a school year's classes from
  Blackbaud and the courses in the Canvas terms chosen on Setup, and lists
  what differs: courses and sections to create, students and teachers to
  add, enrollments to switch back on, existing sections to link (most of the
  same students; ticked at 80% or more), students no longer in a class
  (**Make inactive**, unticked), and names that differ (unticked). The
  person ticks what to do and applies it. Every change is kept with the
  compare, made once, and can be undone (Earlier compares → Undo). Insights
  never deletes anything in Canvas and only touches courses in the chosen
  terms. Only the newest compare can be applied.
* **Matching.** A Blackbaud class (a section and its later terms) is one
  Canvas section, SIS ID `bb-` and the lead section's ID; classes of one
  course and length share a course, SIS ID year and course code. Students
  match on Canvas's SIS user ID (Blackbaud's user ID or host ID, worked out
  at the first compare); teachers on email. Classes can be paired by hand.
* **Getting new courses ready for teachers** (choices on Setup; each is a
  change to tick, never done on its own):
  * **Blueprints.** Courses whose code or name matches a pattern get a
    **Link to the blueprint** change (ticked). A course already linked isn't
    offered again. Syncing a blueprint is its own change, **unticked**,
    because a sync pushes the blueprint to every course linked to it. Undo
    unlinks a course (anything a sync already copied stays). Canvas only
    links courses in the blueprint's account.
  * **Copy last year's course.** A new course without a blueprint can start
    with the content of the newest Canvas course outside this year's terms
    with the same course code. The change names the course it copies from.
    Due dates move from the old course's dates to the new one's (see Course
    rollover). It follows a teacher's choice on Course rollover, and doesn't
    copy at all for a year whose teachers choose first. A copy can't be
    undone (the course can be deleted in Canvas).
  * **Term dates.** One-term courses open and close with their Blackbaud
    term's dates (Canvas's "restrict to course dates").
  * **Tell teachers.** After applying, **Preview the messages** shows one
    message to each teacher with a new course from that compare: a link to
    each course and where its content came from (a blueprint, last year's
    course, or empty). **Send** sends them (by email where Insights sends
    email, otherwise a Canvas message), once per teacher per compare.
* **Home.** For the people who run it, Home says when Blackbaud's class
  rosters changed since the last compare (checked at most every three hours
  while they're using Insights). Nothing runs on a schedule.
* **Attendance.** Insights admins, Requests' editors and the people who can
  see every planned absence see planned absences on the **Attendance** tab
  and can record each one in Blackbaud's attendance, once, after seeing
  exactly what will be sent, with their own Blackbaud sign-in (Attendance
  Manager role), kept for an hour at most.
* **Elsewhere.** Settings → 4-year planner → Advisees can **Read advisories
  from Blackbaud** (shown before anything is saved). The Scheduler can **Fill
  in IDs and codes from Blackbaud** (teachers' emails, courses' Blackbaud
  codes; only empty fields).
* **What's stored.** The connection's tokens, encrypted (collection
  `blackbaud`); the setup choices; links to existing Canvas sections
  (`rosters_links`); the last few compares with what was applied
  (`rosters_runs`: names and Canvas IDs, never grades); on a planned
  absence, who recorded it in Blackbaud and when; a person's own Blackbaud
  sign-in for an hour (`blackbaud_people`).

## New school year

**New school year** (Admin menu, for Insights admins) puts August's work in
the order it depends on: the year's Canvas terms, Courses & rosters' new
courses, sections and class lists, last year's content in the new courses,
advisories, accounts for new students and staff, the year's dates and the
course setup checklist. Each step says where it stands from what Insights
already keeps (it reads nothing from Canvas, Blackbaud or Google to draw the
page), waits while a step it depends on isn't done, and does the step with
the same calls as its own page after a preview and a yes: making the
missing terms, comparing and making the changes ticked by default (never
making enrollments inactive), making the accounts Account changes has
ready and new students' Canvas accounts. The runbook opens it on August 1.

## Advisory planner

**Advisory planner** (Support menu, for Insights admins and the people named
for **Advisory planning**, such as the director of student support and the
head of school) works out next year's advisories on a board. Advisories are
one grade, and students keep their advisor as they move up, so the plan
starts from Insights' advisees (Settings → 4-year planner), moved up a
grade, with the new students [New students from
Ravenna](#new-students-from-ravenna) expects for that year waiting to be
placed. Grade by grade, each advisory is a column of student cards: drag a
card to another advisory (or use its **Move** menu, or the keyboard), add an
advisory for a new grade's advisors, or give an advisory a new advisor when
one leaves. Each advisory shows its size against a target, how many are new
and how many have a support plan (an open academic support plan, or a
differentiation tag the school counts as an accommodation: a marker and a
count, never what it is); cards show who would change advisor and any pair
the school wants kept apart or together, flagged when the plan breaks it.
**Suggest places** fills a grade's advisories with its unplaced students:
evenly, spreading support plans, never with someone they're to be kept
apart from.

Nothing is changed anywhere else. At the end it makes three files: the one
Blackbaud's Advisory Enrollment import takes (`host_id, school_year_label,
this_duration, level_description, course_code, section_identifier`; Core →
System tools → Data import → Advisory Groups), each section's advisors (the
import doesn't set them), and who changes advisor. Blackbaud IDs come from
Canvas's SIS IDs and Ravenna; anyone without one is listed and left out.
Stored: for each school year, the advisories (advisors, grade, section
name), which advisory each student is in (by Canvas or Ravenna ID), the pairs
(no reasons), the target size and Blackbaud's words, and a short history of
changes with who made them (without students' names).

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
  A Canvas course with more than one section can be opened one section at
  a time; only that section's students can answer while it's open, and the
  results stay one set for the course.
* **Make-up.** A reviewer can open a make-up period for the term, until a
  chosen day. Students who were on a course's class list when it was opened,
  and haven't answered, can then answer it on their own (it's on their
  Home), with no teacher reopening it. Reviewers can message those students
  from Not done yet. Make-up answers to a course whose results are already
  shared join those results.
* **Students** see open evaluations for their own courses and answer once.
  A section's comment is required when they disagree
  with something in it (how strongly is set on Questions).

**BigQuery.** Set `EVALS_BIGQUERY_TABLE` (for example
`CourseEvals.Student_Responses`) and the nightly job appends new
responses to it, one column per question (teacher and course as named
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

## Scope & sequence

Unit plans, vertical alignment and cross-cutting themes, for
curriculum review and accreditation. Teachers open it from **Scope & sequence** in the
Insights menu (under Courses); it shows for anyone who teaches a course.

* **Teachers** write a page for each course they teach: a description and
  units, each with a description, about how many class sessions, essential
  questions (or enduring understandings), example summatives, materials and
  texts, links to other courses, and checks against the shared lists (skills,
  themes, or any list the team adds), each with a sentence on how it shows up.
* **Summatives come from Canvas** (assignments marked "(S)" or in a summative
  group): title, due date and a type from keyword rules on the title, which
  teachers can correct. Never grades or anything about students. Canvas only
  lets teachers read their own courses, so a copy of each course's summatives
  is kept in Insights and refreshed when its teacher or an admin opens it.
  Scope & sequence covers every course that runs this school year, including a
  semester that's already over.
* **Earlier years of the same course.** A course code (M500) is the same
  course whoever taught it. On a course page, **Earlier years of M500** →
  **Look for earlier years in Canvas** reads the Canvas courses with that
  code from the last eight years (every teacher's for curriculum leads and
  admins, a teacher's own otherwise), and their summatives can be chosen as a
  unit's examples alongside this year's. Leads can read every course's
  earlier years at once on Progress (**Read earlier years of every course**).
  **Start from last year** keeps the examples last year's page chose.
* **Documents linked from Canvas.** When it reads a course's summatives,
  Insights also collects the links to Google Docs, Slides, Sheets, Forms,
  Drive folders and Sites in the course's Canvas modules (link items),
  assignment instructions, pages and syllabus, with where each is linked. A
  teacher editing their page picks a unit's **Documents** from them, grouped
  by module, or pastes any link; units started from modules bring their
  module's documents along. Only the links are kept, never a document's
  contents. A document linked in, or attached to units of, two or more
  courses connects those courses (attachments on draft pages count once the
  page is ready). With [Drive titles](SETUP.md#drive-titles) on, the list
  shows each document's real title, who can open it, and what's in a linked
  folder, read from Drive *as the teacher looking*, so they only see what
  Drive already shows them.
* **Timeline.** Every summative with a due date, on its date, in rows by
  grade (from each course's grades), department or course, filtered by
  department and type. By grade or department, each week is shaded by how
  many summatives fall in it, with each row's busiest week called out; by
  course, each unit is a bar from its first example summative to its last.
  The same is available as a list by week.
* **Connections.** Start from a course, a shared-list item or a document and
  see what it's tied to: the items its units check, courses its units link
  to, courses it comes after (the course guide's rules, including the
  planner's "Comes after"), and documents; then what's tied to two or more
  of those. Click anything to explore from it. Beside the picture, the same
  connections in words, with the units and sentences behind each.
* **Start units from Canvas modules.** For teachers who organize Canvas by
  unit: while editing a course page, **Start units from Canvas modules** lists
  the modules of this course's Canvas courses (this year's and earlier
  years'). Each ticked module becomes a unit, in order, titled like the module
  (a leading "Unit 3:" is dropped), with the summatives inside it as the
  unit's examples. Modules named like weeks or resources ("Week 4", "Start
  here", "Resources") start unticked. Only module and item titles are read;
  nothing changes in Canvas, and nothing is saved until the teacher saves.
* **Courses from earlier years.** A course that isn't running this year
  (taught every other year, or last offered a while ago) can still be added:
  under **Add a course from an earlier year** at the bottom of the overview,
  find its Canvas course from an earlier year and add it. Its summatives come
  from that course, and its Canvas teachers (and whoever added it) can write
  its page. Curriculum leads and Canvas admins can add any course; teachers
  can add their own. **Remove from** (the year) removes it again (a page already
  written is kept).
* **Who sees what.** Every teacher can read the overview, alignment and the
  across-departments view. A page that's still a draft, and the comments on a
  course, are visible only to that department's teachers and curriculum leads
  until the page is marked ready. Completion figures and the self-study
  documents are for curriculum leads. Students can't open it. Earlier school
  years are kept read-only.
* **Review.** When a teacher marks a page ready, curriculum leads see it on
  Home and at the top of **Progress and documents**. A lead marks it
  **Reviewed**, or sends it back to draft with a comment saying what to
  change. Changing a reviewed page sends it back for review. Every review,
  send-back (with its comment) and change after review is kept for good in a
  **review record**, by course and school year: a table on Progress and
  documents, a Review history on each course page, and a downloadable
  Course review record for the self-study.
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
`cmap_pages`, `cmap_evidence`, and `cmap_drive` for Drive titles). Besides
the course reads it shares with other parts, it needs the Canvas pages scope
to find links on pages (without it, pages are skipped). Nothing in it
uses AI.

## Former students

On **Settings → Former students**, admins see students who
have graduated (their class year has passed) or aren't in any active course,
from the 4-year planner's last read of Canvas (read every student again
first). Between terms, when nobody is in a course, only graduates are listed,
so a current student is never offered. For each, it shows what Insights still
keeps.

In three steps: tick students (or a whole class), choose what to delete (4-year plan and
profile, absences and test bookings, work recovery, academic support, college
counseling, class attendance counts, arrivals and exits checklists, schedule
change requests, AI use disclosures, and the student's own notifications and
personal settings), then check the summary, **Download their records** as
JSON if the school keeps them, and **Delete for good**. Deleting the 4-year plan also deletes the
last five of those: the student then leaves this list, so nothing else would
be left where no one could find it. College counseling is unticked to start,
so past classes stay in Results by college; delete it another year. Each deletion is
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

Insights admins open **Usage** from Home (or Settings → Getting started and admins) to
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
