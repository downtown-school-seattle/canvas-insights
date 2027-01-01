# Changelog

Each release lists what changed and any step needed after deploying
(**Upgrading**). Releases are tagged `vMAJOR.MINOR.PATCH`.

Each entry ends with who made the change, like *(Hudson)* or *(Tim)*, and
who suggested it if that was someone else. Changes not yet in a release go
under **Unreleased**; a test checks that each one is signed.

## Unreleased

- **Student support opens much faster.** Each course is read in three lanes at once, ten courses at a time (was
  one after another, six at a time), over kept-open connections. The page shows how far the read has got, Home
  starts it for the people who can open Student support, a read up to an hour old shows at once while a new one
  runs, and each person stays on the same instance (one web worker with more threads, session affinity) so the
  read in memory is found again. Patterns shares all of it. *(Hudson)*
- **Conway's Game of Life.** Type **life** (or **conway**) in Find: the Game of Life plays behind the page in the
  school's colours, starting from Gosper's glider gun and a scatter of cells, with pause, step, draw and a new board.
  A little surprise: off for anyone who switched surprises off, never for students, never over the page's words. *(Hudson)*
- **Class calendars: the school's own colours need one more scope.** Adding custom event labels changes each
  calendar's settings, which `calendar.events` doesn't allow, so Insights now asks for
  `https://www.googleapis.com/auth/calendar.calendars` just for that, and falls back to Google's colours without
  it. Add it to the web app's domain-wide delegation entry. *(Hudson)*
- **Running now.** A button next to the bell lists long work going on the server, with how far each has got:
  schedule builds (now run in the new `insights-tasks` job for up to 10 minutes, with their stages), course copies
  Canvas is making, Drive handovers Google is doing, and class calendar runs. Whoever started each gets a
  notification when it's done. IT adds the job with `python3 scripts/setup.py tasks`; until then builds run while
  the page waits, as before. *(Hudson)*
- **Class calendars: nightly, with progress and a notice.** The job now runs once a night (or each Monday,
  chosen in `python3 scripts/setup.py calendars`) instead of every 20 minutes; running setup again removes the
  old schedules. Admin → Class calendars shows a run's progress while it goes, each person is saved as they
  finish, and whoever started a run is notified when it's done (the people named for Class calendars, if a
  scheduled run goes wrong). Runs split across tasks now all do what was asked. *(Hudson)*
- **Sign-in.** Records → Sign-in brings in the school's own sign-in compliance script. It shows who signed in
  through Sign In App each school day, by grade, against the students Blackbaud expected (enrolled and not
  absent), plus staff from their group. It also shows students not regularly signing in, by rules an admin sets
  (days missed in a row, or a share of recent days), each person's history, and a trend line. Students are
  matched by an admin's own match, then email, then a name only one entry has (never a guess). Absences come
  from chosen Blackbaud excuse types or from words, with exclusions first. The `insights-signin` job
  (`python3 scripts/setup.py signin`) posts the grade summary to a Slack channel at a set time and tells the
  people named for Sign-in about students newly not signing in, then looks again in the evening. History is kept
  for the school year. *(Hudson)*
- **Sign-in: least signed in, advisors and messages.** A Least signed in list ranks every student by school
  days signed in this year. When a student starts not signing in regularly, their advisors hear too. Admins and
  the people named for Sign-in can tick students and send each student and/or advisor a Canvas message from
  themselves, with the student's name and the reason filled in.  *(Hudson)*

- **Class calendars.** Admin → Class calendars puts every teacher's and student's classes from Blackbaud in their
  own Google Calendar, colour-coded (colour rules by course name or code), and keeps them up to date: the
  `insights-calendars` job (`python3 scripts/setup.py calendars`) reads Blackbaud every 20 minutes in the school day
  and only changes calendars whose classes changed, checking every calendar in full each night. A class is one
  series a month (RDATEs, so rotating schedules work), about a hundred events a student a year rather than a
  thousand, worked many people at a time and optionally split across Cloud Run tasks. Only its own events are ever
  touched, and earlier months are left alone. Try it on one person first; the setup check watches the job. Merges
  now also redeploy the accounts and class calendars jobs. Then, with what the school's own sync script learned:
  Activities and Advisory too; one day and one offering type a Blackbaud request; meetings checked against the
  rosters and the Academic Master Schedule, with left-out meetings added back and a strict check that stops
  before touching Google; never emptying calendars when Blackbaud goes quiet; colour rules by block with the
  school's own colours as custom event labels; free-time words; section-name titles; nonsense rooms hidden; and
  replacing the old script's events. *(Hudson)*

- **Email signatures, in place of Signature Satori.** Admin → Email signatures designs them: templates of blocks
  (text with fields from Google's directory, labels, links and colours; logo; each person's photo; links and icons;
  divider; space; campaign banner; pasted HTML that's cleaned on save), stacked or side by side with a line between,
  for staff, students, units or departments; campaigns on dates; fields people fill in themselves
  on Your settings, with their preview; images served publicly. Account changes sets each person's own on every
  address they send as. *(Hudson)*

- **Adoptable by other schools.** docs/ADOPTING.md, the whole path from a Google Cloud project to the first week;
  `python3 scripts/setup.py demo` hosts the public demo as its own Cloud Run service (invented people, no
  secrets, one instance, starts fresh every two hours). *(Hudson)*
- **Offboarding as complete as onboarding.** Graduates can move to an alumni unit and be suspended later (or kept);
  Arrivals & exits starts exit checklists for the whole graduating class (reason Graduated); a leaver's checklist
  follows their Google account, Drive files and door access from Account changes, and says Final transcript sent
  for graduates. *(Hudson)*
- **The rest of an account manager in Account changes** (in place of Patronum): signatures from the school's
  template, school calendars in people's lists, a shared drive for each class in Blackbaud, leavers' Drive files
  handed on after the grace days, and door access kept in step in UniFi Access through its API (replacing the
  door-access list). Each is switched on in Setup, planned with the accounts, made by a person or left to the
  accounts job, and checked by the setup check. *(Hudson)*
- **New school year** (Admin menu): August's work as one guided run in the order it depends on (Canvas terms →
  courses, sections and class lists → content → advisories → accounts → dates and course setup), each step with
  where it stands, a preview and a yes, using the same calls as its own page. *(Hudson)*
- **Joining, step by step.** New students from Ravenna shows each coming student in one row: Blackbaud ID,
  Blackbaud, Google, Canvas, classes, advisor and checklist, each ticking itself. Insights admins make new students'
  Canvas accounts from it once their Google account is there (school email login, Blackbaud ID as SIS ID, as
  themselves, after a confirm); their checklist links to the account. Joining checklists' advisor step ticks from
  the advisory planner. A student who withdraws in Ravenna gets a checklist of what to undo (Blackbaud record,
  Google suspension date, Canvas enrollments), which turns back if they're listed again. *(Hudson)*
- **Brothers and sisters don't duplicate parents.** The Ravenna import files leave out parents already in
  Blackbaud (with a parent role, matched by email and first or last name) and parents added for a brother or sister
  in the same files; the new student's relationships use the IDs those parents have. *(Hudson)*
- **Blackbaud IDs generated for new students.** New students from Ravenna → Setup → Student's Blackbaud ID →
  Generated: class year, the year of school they start in, then the next number from 101 (292103), given at the
  check, used as host ID and student ID, and kept for good. Parents follow with 1, 2... New Google accounts carry
  the student's ID as their Employee ID. *(Hudson)*
- **Spouses in the Ravenna import files.** New students from Ravenna adds a Spouses file (two parents in one
  household), after Relationships and in its columns, so the same Blackbaud import template works. Candidates are
  now found in Blackbaud by their host ID (they were only matched by name), including in July and August, when
  students starting that fall are still candidates for the year about to start. *(Hudson)*
- **New students' accounts follow Ravenna.** Account changes counts the students Ravenna says are coming, once
  they're in Blackbaud as candidates (or, without Ravenna, candidates with Blackbaud's enrolled status). The nightly
  accounts job now checks Ravenna first. *(Hudson)*
- **New students get their accounts before their first day.** From August 1 (Account changes → Setup → **New
  students before their first day**), students Blackbaud's admissions lists as enrolled for the coming year
  count as joining: their Google account, unit and groups are made, and they're on the door and sign-in lists.
  A family's email is never used as theirs. **Joining checklists** from Ravenna now tick **In Blackbaud** and
  **Google account** themselves. *(Hudson)*
- **Next year's Canvas terms from Blackbaud's.** Blackbaud → Setup lists the terms Canvas doesn't have yet,
  with Blackbaud's dates, and makes the ticked ones in Canvas as you, then chooses them. A new runbook duty
  (July 20) says when. *(Hudson)*
- **Advisory planner** (Support menu, for admins and the people named for Advisory planning): next year's
  advisories on a drag-and-drop board, grade by grade. It starts from this year's advisees moved up a grade,
  with Ravenna's new students to place; each advisory shows its size against a target, new students and
  support plans; cards show advisor changes and pairs to keep apart or together. **Suggest places** fills a
  grade evenly. It changes nothing elsewhere and ends with Blackbaud's Advisory Enrollment import file, each
  section's advisors, and who changes advisor. The runbook offers "Pair next year's advisories" in April.
  *(Hudson)*
- Staff accounts from JumpCloud: Account changes' setup asks for a JumpCloud **service account** key (not a
  person's) and the group bound to Google Workspace, and the setup check tests the key and says if no group
  is named. With JumpCloud on, Insights leaves staff's Google suspensions (and turning them back on) to
  JumpCloud, whose Google Workspace integration does it, so the two never both act. *(Hudson)*
- New students from Ravenna, followed through: **joining checklists** for chosen students (two steps: who,
  then their first day) in Arrivals & exits, each with a **records from their last school** step naming it
  and no work-recovery step; a checklist opens with **Still coming?** if Ravenna stops listing the student.
  Looking ahead counts Ravenna's students in their own grades for the year Ravenna is set up for, unless a
  number is typed in. The setup check tests the Ravenna key. Every arrival checklist now has the records
  step. The runbook offers four newer yearly duties (Ravenna to Blackbaud, joining checklists, the
  retention review, account changes before the first day) to runbooks that already exist. *(Hudson)*
- Pull requests can keep chosen screenshots in the repository: a line in the description such as
  `Screenshots: lifecycle, admits` has CI push the matching desktop and phone screenshots (at most 40)
  to the branch `screenshots/pr-N`, for reviewers and sessions that can't download run artifacts. The
  job runs none of the pull request's code and skips pull requests from forks. The demo tour and
  quality check now include Docket's templates and starting one. *(Hudson)*
- Account changes, New students from Ravenna and Data retention work like Insights' other step-by-step
  jobs. Making account changes is two steps (choose them, then check what will happen). The Ravenna
  import files are two steps (who goes in them, then the six files numbered in Blackbaud's order).
  Deleting leavers' accounts is three (choose, hand on Drive files, type the number). Long setup forms
  come in titled parts with fields that line up, and a sortable column with a hidden heading now names
  its sort button for screen readers. *(Hudson)*
- From review of the new admin tools: a change still in its grace days can't be made early through the
  server either (only the page stopped it before); Blackbaud's email write sends a user's id and email and
  refuses any other field; and the account-change and Ravenna import files are guarded against
  spreadsheet formulas like every other download, with phone numbers left as written. *(Hudson)*
- **Admin tools** in Canvas's left-hand menu: a second menu item, shown by Canvas only to account
  admins and opened by Insights only for its Insights admins (and the Ravenna list, who see only that
  tool; anyone else is told who to ask). It lands on a page with Account changes, New students from
  Ravenna and Data retention, each saying where it stands from its last check, a warning when the
  accounts job's last run didn't finish, and links to the accounts check, the history and Settings.
  Upgrading: open the LTI developer key in Canvas and **Save** it again so Canvas reads the new
  configuration (with **Paste JSON**, paste `scripts/canvas_config.py`'s new output first). *(Hudson)*
- **Account changes** (Admin menu): the accounts check's findings, made. Each check compares the school's
  records with Google Workspace (and JumpCloud for staff, if a school uses it) and plans who needs a
  Google account (the school's email pattern, unit and groups), who's back (turned on again) and who's
  left (suspended after the grace days, moved to a former unit, out of the school's groups), with end
  dates for temporary staff and holds. Ticked changes are made by an admin; each kind can be left to a
  new nightly **accounts job**, which stops if the records shrink suddenly, never suspends more than the
  school's limit, only suspends people it saw in the records before, and never touches the never-touch
  list or accounts outside the units it manages. New emails are written back to Blackbaud with the
  admin's own sign-in and read back (a Blackbaud import file if Blackbaud doesn't keep them), and lists
  for door access and the sign-in app are downloaded and marked done. **Needs a second maintainer's
  review:** this adds one Blackbaud write, `PATCH /v1/users` (a person's email), to `ALLOWED_WRITES`.
  Upgrading: nothing unless you use it; then add the Google scopes and the job in
  [SETUP.md](docs/SETUP.md#the-accounts-job). *(Hudson)*
- **New students from Ravenna** (Records menu): students Ravenna ADMIT says are enrolling, compared with
  Blackbaud's students and candidates, and the six Blackbaud import files (candidates, parents,
  relationships, roles, decisions, sending schools) made for the new ones in the school's own columns
  and words. Reads only what the files need from Ravenna (never race, ethnicity, scores, aid or form
  answers) and changes nothing anywhere; the accounts job tells the admins and the people named for it
  when someone new is ready or someone has withdrawn. *(Hudson)*
- **Data retention** (Admin menu): the school's retention rules written out as a policy to adopt, a check
  of suspended and unused Google accounts, Insights' own records and the yearly reviews against it, and
  the actions to act on it: hand a former account's Drive files on, delete accounts past the rule (only
  after their files are handed on, with the number typed to confirm), suspend unused accounts, trim
  Insights' history of changes. Nothing here runs by itself; the accounts job only checks. *(Hudson)*
- Docket: a task can count toward a goal. Open it and pick one or more goals under **Goals**; anyone who
  can change the task can, and people from outside school never see goals. A goal's progress now counts
  its projects' tasks and its linked tasks, each task once, and its page lists the linked tasks (one
  you can't open shows as "A private task"). The goal page's project ticks never showed which projects
  were linked, and someone who couldn't change the goal saw no projects at all; both are fixed. When
  the sidebar is hidden, its icons now stay as a narrow strip you can click, which opens out while the
  pointer rests on it or something in it has keyboard focus. *(Hudson)*
- A public address for the links people open outside Canvas: the catalog for families, calendar links
  and the logo in emails. A small Cloudflare Worker at a school address (`insights.yourschool.org`)
  passes on only those pages, and `python3 scripts/setup.py public` points the links at it. The setup
  check tests that the address reaches this Insights and nothing meant only for Canvas. Optional, and
  links already handed out keep working ([docs/PUBLIC-ADDRESS.md](docs/PUBLIC-ADDRESS.md)). Upgrading:
  nothing to do unless you want it. *(Hudson)*

- Docket fixes from its first day. A task of your own (outside any project) said "Not found" when opened:
  on Firestore, asking for tasks with no project has to be sent as Firestore's "is null" filter, and the
  stand-in Firestore in the tests now refuses the old form, as the real one does. Once Docket has its own
  item in Canvas's left-hand menu, Insights' menu leaves it out (Find and Home still reach it); **Also
  list Docket in Insights' menu**, under Settings → What Insights does, puts it back for staff Canvas
  doesn't show it to. The school's logo and the app's name now have a thin rule between them in both
  menu bars, a wide logo stays readable, and its white background no longer shows as a box. The accounts
  check, when Google's directory refuses, now gives Google's reason, and names the fix when the Admin SDK
  API is off in the project (it said the admin wasn't one). A card's title keeps room for itself, so a
  student's course name on Student support no longer runs into its grade. A link that opens one of
  Insights' own pages in a new tab now opens it through Canvas (or in place), not at Insights' own address,
  where it could only say "Open Insights from Canvas"; Canvas tools' course links, after moving there from
  another page, pointed at Insights instead of Canvas. Upgrading: nothing to do. *(Hudson)*

- Setup steps name the settings pages as they are now: Docket is turned on under Settings → What
  Insights does (docs/DOCKET.md and the setup script's last message said the admins' page), the setup
  check is under Getting started and admins, and Slack under Messages and links. docs/DOCKET.md now says teams from a Google Group need the Cloud
  Identity API turned on, and that Docket adds no domain-wide delegation scopes. Upgrading: nothing to
  do. *(Hudson)*

- Guides for students, and an easier way to turn guides off. The first time a student plans next year on
  the 4-year plan, fills in a request (an absence, a test booking, a schedule change), or opens their own
  work recovery or academic support plan, a short guide points out each step and ends on what happens
  after they send. Every guide now has **Don't start guides by themselves** under its buttons, which turns
  them all off and says where to turn them back on; stopping one guide with × says it won't start by
  itself again. Your settings' Guides section says which pages have guides, and changing it there takes
  effect straight away. A new guide, "Students: getting around Insights", points students to everything
  they can do, and the guides index lists the student parts of the shared guides. *(Hudson)*

- The guides caught up. Eleven new how-to guides: Home, the bell and Your settings; Docket (with Ask a
  team, approvals and meeting notes); What's expected; the weekly support meeting; accommodations at the
  start of term; the school-year runbook and handing over work; Patterns; the Scheduler; a teacher's
  course view; Student support; and the accounts check with changes in Canvas and Blackbaud. The index
  is grouped by who it's for. Menu names in the guides and feature notes match the menus again (no more
  "Academics"), a few button names that had changed are corrected, and the step-by-step help on Scope &
  sequence, academic support and work recovery is back (it was left out when those pages got the new
  look). A test now fails if a menu page has no guide, a guide names the wrong menu, or a guide isn't in
  the index. *(Hudson)*

- Pages that are easier to take in. Rare jobs done in order now go a short page at a time, with each
  step listed across the top, Back working, and a summary to check before anything changes: copying
  content into next year's courses, Courses & rosters (compare, choose, make the changes, tell
  teachers), End of term, starting an arrivals or exits checklist, and clearing former students'
  records. Getting started walks through setup: Start opens each step's page with a bar at the foot to
  mark it done and go on. The Insights admins' settings, once one very long page, are now seven pages
  (Getting started and admins, Your school, What Insights does, Messages and links, Who handles what,
  Former students, Everything that changed); old links still land in the right place. Backgrounds
  now say what a part is for: setup on a working page sits in a sunken grey well, what's asked of you
  has the school-colour tint, and long lists have bands where each group starts (support lists by how
  serious the flags are, rollover by what each course has, Blackbaud classes by whether they're in
  Canvas yet). *(Hudson)*

- Colour means the same thing everywhere. A school colour that looks like Insights' red, amber or green
  (maroon, orange, gold, forest green) now stays on the top bar, the wordmark and the main buttons, and
  the year strip, card edges and highlights use a quiet shade of it, so ordinary things no longer look
  like warnings or like "done". Support lists show two levels: red with "!" for a low grade or nothing
  turned in, amber with a quarter-filled ring for missing work, and one coloured edge per row instead of
  red on every name. Statuses carry a shape as well as a colour (Docket: an empty ring for to do, a
  dashed ring for in progress, a clock for waiting, a tick for done, and a "!" on late dates), so staff
  who can't tell red from green can still read them. The planner's subject colours are a new tested set
  that stays apart for colour-blind readers and in dark mode, and each block names its subject. *(Hudson)*

- Controls look the same everywhere. Every tick box and choice is now in the school's colour (some were
  the browser's own blue), the boxes some older pages draw themselves have the kit's corners, and password
  boxes (like Slack's token) match the other fields. The second line under a name in lists (a term, a note)
  now comes from one shared style. The automatic quality check now fails a page whose fields aren't shaped
  or sized like the kit's, or whose tick boxes aren't in the school's colour, so it stays this way.
  Upgrading: nothing to do. *(Hudson)*
- Docket opens faster: its first download is about half what it was (about 205 KB compressed, from 385 KB).
  The text editor, the calendar, timeline and dashboard views, the date picker's calendar and the screens
  used less often (templates, Jira import, meeting notes, settings, admin, goals, workload, teams) now load
  the first time they're opened. Docket's buttons and fields are now the same size and shape as Insights'
  (34px tall, 30px with compact spacing in Your settings; the same corners and focus ring), and Docket follows
  the compact setting too. Unused pieces were removed. The automatic quality check now really checks Docket
  in dark mode (Docket set its own theme after the check had picked dark). Upgrading: nothing to do.
  *(Hudson)*
- On phones, lists with three or more filters fold them (and the sort) behind one **Filters and sort**
  button, so the first rows show straight away; the search box stays out. Short lists, such as Students,
  now sit in a card that fits them, so rows (and the row open beside the list) reach the card's edges.
  Upgrading: nothing to do. *(Hudson)*
- Docket design pass. Requests is now **Ask a team** (Insights' own Requests keeps its name); a team's tab
  for its forms is **Request forms**. Requests gather in a "Requests" section at the top of projects that use
  sections, meeting-note tasks go into the section you choose, and tasks in no section show last, as **No
  section**. Approvals waiting on you show on Docket's Home and as a count in the menu. The dashboard draws
  in Insights' colours (the school's colour, grey, and amber, green and red only for waiting, done and late),
  and Home is laid out like Insights' Home. On phones: subtitles wrap instead of being cut off, calendar
  task names get two lines, and every project view fits across the screen. Screen readers now hear names
  that match what's shown (status words, not codes), and label colours are dark enough to read. The
  automatic quality check now opens every Docket screen too, on desktop, phone and dark. Upgrading: nothing
  to do. *(Hudson)*
## v1.3.0 (2026-12-24)

Changes by Hudson.

### Upgrading

Everything below in one place; each entry also says what it needs. Nothing here is required to keep
Insights working: every new part stays off, or optional, until someone sets it up.

- **Canvas, the API key, only if it enforces scopes:** for What's expected, add
  `url:GET|/api/v1/courses/:course_id/assignments/:id` and `url:GET|/api/v1/courses/:course_id/users`
  (and to `API_SCOPES`). The Setup check now tests both.
- **Optional, Docket** (team tasks for faculty and staff): `python3 scripts/setup.py docket`, then
  docs/DOCKET.md, and turn it on in Settings → Insights admins. A second LTI developer key gives it its own
  item in Canvas's left-hand menu.
- **Optional, Slack:** Settings → Insights admins → Slack: make the app from the manifest shown there and
  paste its bot token.
- **Optional, the accounts check's Google side:** in the Google Admin console (Security → API controls →
  Manage domain-wide delegation), give the web app's client ID
  `https://www.googleapis.com/auth/admin.directory.user.readonly`, then choose a Workspace admin under
  Admin → Accounts check.
- **Optional, Veracross instead of Blackbaud:** docs/VERACROSS.md.
- **Optional, official notes pilot:** the support team picks the Blackbaud advanced list that holds official
  notes, in Settings.
- **Running from a checkout without Docker:** run `npm ci && npm run build` in `frontend/` once and after
  each update, or the classic pages show. Docker and Cloud Build need nothing.
- **GitHub and Google Cloud settings** only an admin can change: docs/REPO-SECURITY.md.
- **Settings → Insights admins → Setup check** afterwards says whether anything is still missing.

### Changes

- Docket's date picker: when today was the chosen day, its number was blue on blue and couldn't be seen.
  Docket also moves to react-day-picker 10 and TypeScript 7. *(Hudson)*
- Docket: tasks from meeting notes. Paste notes (Create → Tasks from meeting notes, or a project's menu)
  and Docket finds the action items: checkboxes, "Action:" lines, anything under "Next steps", and "Maya
  will …". It fills in who and when ("by Friday", "due 1/15"), you check and fix each one, and they're added
  together, labelled meeting. Plain rules, no AI, and the notes aren't kept. Upgrading: nothing to do.
  *(Hudson)*
- Setup check covers more: Slack (connected, or why messages stopped), Veracross when it's chosen, the
  accounts check's Google access (naming the scope to add if it's refused), Docket's database, and the two
  Canvas reads What's expected uses. docs/SETUP.md has a short list for before the first real day.
  Upgrading: nothing to do. *(Hudson)*
- Docket requests and approvals. A team's leads add request forms (Tech help, Facilities, Buy software)
  on the team's new Requests tab; anyone on staff fills one in from Requests in the menu, and it becomes a
  task in the team's project. The person who asked follows it under My requests, seeing only its status,
  who has it and its date. Any task can ask one person to approve it, who sees just that task under To
  approve and approves or sends it back with a reason; a waiting task can't be marked done, and a form can
  require approval for everything sent with it. Upgrading: nothing to do. *(Hudson)*
- What's expected cards come with next year's copy of a course (Course rollover or Courses & rosters): the
  copied assignments get last year's cards, matched by name, with the course's changed word meanings. Answers
  shared with last year's class stay behind, and a card a teacher has started is never replaced.
  Upgrading: nothing to do. *(Hudson)*
- Docket and Insights work as one. Docket's notices show in the bell, and reading them there or in Docket's
  Inbox counts in both. Find (Ctrl K) finds your tasks and projects and starts a new task. Hand over work
  moves a colleague's open Docket tasks, and can undo it; private tasks are only counted, never shown. The
  school's breaks, exam weeks and events are on Docket's calendar, timeline and date picker. Calendar links
  can include your Docket due dates (tick it in Your settings). On the runbook, Make a Docket project turns
  the duties you tick into one project, with their owners and dates. Also fixed: the project, assignee,
  date and priority choices in Docket's New task window opened behind it. Shows only where Docket is on.
  Upgrading: nothing to do. *(Hudson)*
- Docket templates: **Create → Project from a template** starts the year's recurring work as a project,
  with sections, tasks, checklists, dependencies, milestones and dates for the chosen school year (or from
  someone's first or last day). Comes with eight: safety drills and emergency readiness, the Blackbaud
  year-end rollover, accounts and access at year end, vendors and software contracts, student and staff
  devices, network, cameras and door access, a new staff member, and a staff member leaving. Roles become
  people when it's started, and each person hears once. A lead can save any project as one of the school's
  own templates. Built-in templates name no one and hold no codes or account numbers.
  Upgrading: nothing to do. *(Hudson)*

- Add to Docket: a button on the school-year runbook, course rollover, course setup, handovers and the course
  catalog that makes a Docket task from what's on the page, with its name, date and a link back filled in.
  The page then shows the task and how it's going, and Home has a card with your Docket tasks due this week.
  Nothing about students can become a task, and finishing a task changes nothing in Insights. Shows only
  where Docket is on. Also, closing any dialog now puts the keyboard back on the button that opened it.
  Upgrading: nothing to do. *(Hudson)*

- Docket: team tasks and projects for faculty and staff, inside Insights (off until turned on, in Settings →
  Insights admins). Each project as a list, board, calendar, timeline or dashboard; My tasks and an Inbox;
  goals and workload; importing from Jira; Google Calendar and Drive for people who connect them; and
  Insights' own Slack and email. It wears the school's colors and logo, Insights' typefaces and each person's
  light, dark and text size choices. Students and families can't see or open it, a Canvas admin role alone
  doesn't make anyone its admin, its tasks are kept in a database of their own, and its code is in a folder
  of its own (`docket/`). It can have its own item in Canvas's left-hand menu, with a second developer key.
  Upgrading: nothing changes until you set it up: `python3 scripts/setup.py docket`, then docs/DOCKET.md.
  *(Hudson)*

- Builds now install exact, checked packages, so a changed or tampered package fails the build instead of
  shipping: Python from `requirements.txt` with hashes (made from `requirements.in`), GitHub Actions pinned by
  commit, axe-core by version; Dependabot proposes weekly updates as pull requests, and tests keep the pins
  honest. docs/REPO-SECURITY.md is a checklist for the GitHub and Google Cloud settings only an admin can
  change (what puts code into production, protecting `main` and release tags, accounts, free security
  features). Upgrading: nothing to do; `pip install -r requirements.txt` still works. *(Hudson)*

- What's expected (off until turned on, separately for teachers and students, in Settings → What's
  expected): a card under an assignment with about how long it should take, how much is enough, what done
  looks like and what to skip; the school's meanings for instruction words like "annotate", shown when the
  assignment uses them; a private second look for teachers at words like "everything"; and a private
  "How much is enough?" question students send their teacher, answered on Student questions and, if the
  teacher likes, on the card for the class. No generative AI: every word comes from a teacher or the
  school's list. Upgrading: if the Canvas API key enforces scopes, add
  `GET /api/v1/courses/:course_id/assignments/:id` and `GET /api/v1/courses/:course_id/users` (docs/SETUP.md).
  Suggested by DTS's director of student support. *(Hudson)*

- A look at every page on a computer, a phone and in dark mode, with what it found fixed: rows of figures
  side by side again (College counseling results, Usage's "Is it working?"); evaluations' "Most room to
  grow" and "Strongest" use the whole width; only heavy days stand out on the test & project calendar, and
  its five days fit across a phone; the Canvas card's buttons on Scope & sequence wrap instead of running
  into the next card; Hand over work reads as one line; Who's changing opens on the list that has people;
  whole-school requests and AI disclosures use the shared tick column (with tick all); class chips in
  Requests line up; the blocks table is as wide as it needs; rooms, the checklist editor and the
  evaluation statements fit a phone; stacked phone rows keep a value and its note together, with the tick
  box beside the name; long buttons wrap on a phone; file boxes, selects and older boxes match the rest;
  quiet dashes instead of "No flags" on every row; the Asked of you dot stays beside its title.
  *(Hudson)*
- Fixes: Arrivals & exits and the scheduler's Overview no longer show "Page not found" when reloaded; the
  build views' tab underline no longer floats down the page; Student support's "Missing (14 days)" header
  wraps instead of being cut off; the runbook's duties say "gradebook check"; in dark mode, the 4-year
  plan's course tags and the vertical alignment table's matches are readable. *(Hudson)*
- The automated quality check now looks at every tab of every page, in dark mode as well, and catches
  what the eye found: tables that scroll sideways, squeezed boxes and text, tick boxes centred on wrapped
  labels, flat charts, figures stacked in one column, buttons outside their card, cut-off search hints, a
  stray tab underline and "Page not found". Its dark pass now really is in dark mode. The demo has DTS-length tag and accommodation names to test
  against. *(Hudson)*

- Scope & sequence timeline by grade or department: one column per week, taller when busier and split by
  type, on one scale across rows; point at a week to see what's due. Course-by-course keeps its dots.
  *(Hudson)*
- Tables with a tick column have a box in the header that ticks or unticks every row shown (it follows
  Find), first on Course setup. *(Hudson)*

- Second school color (optional, Settings → Insights admins → Logo and color): marks time and what's new
  (today on the year strip, this week on term strips, the class on now, "New" tags, unread notifications,
  a thin band at the top). Never text; Insights shades it to stand out in light and dark. *(Hudson)*
- Dark mode is lighter (slate rather than near-black) and drops the school-color strip on the menu bar.
  *(Hudson)*
- Settings: areas are a grouped list beside the page (a dropdown on narrow screens) instead of one long
  tab row. *(Hudson)*
- Patterns → Who's changing shows the running grade and its two-week change as numbers, with a line
  scaled to the student's own range; the change matches "What changed". *(Hudson)*
- "Report cards" is now "Gradebook check", which is what it is. *(Hudson)*
- Fixes: the notifications panel no longer overflows; course evaluations' "Agree" is a lighter step of the
  school color; Student support's table fits the page (long tags cut short, the part every tag shares
  trimmed); side-by-side form fields line up when a label wraps; the course setup checklist editor's layout;
  tick-boxes and list rows line up on the first line; dialogs no longer slide in from the side. *(Hudson)*

- Student profiles: the course list under the term strip is tidier. Every course has the same two
  lines, grades line up on the right, and missing work stands out in amber while "Nothing missing" stays
  quiet. *(Hudson)*

- Veracross, read-only: Insights admins can choose Veracross instead of Blackbaud for student records
  (Settings → Insights admins → Student records), connect it with an OAuth application's client ID and
  secret, and check the connection. Courses & rosters, the roster watch, the accounts check, advisors and
  the scheduler's fill-in read from it. Class times, academic records, official notes, class attendance
  flags and recording absences still need Blackbaud. Not yet tried with a real school; see docs/VERACROSS.md.
  *(Hudson)*

- Behind the scenes: Insights now reads years, classes, rosters, students and class times through one
  student-records interface (`insights/sis.py`), with Blackbaud behind it. Nothing changes for anyone;
  it's the groundwork for Veracross. *(Hudson)*

- **Security fixes from a review.** Calendar links are kept only as a hash,
  pause after 60 days without opening Insights, and are turned off when
  someone's work is handed over or the accounts check finds they've left.
  Downloads (counseling questionnaires, course requests) can't carry
  spreadsheet formulas. Medical official note types are never shown, even if
  Settings maps them to something else. No page or answer is kept by the
  browser, and the Blackbaud roster check needs the page's token like every
  other change. *(Hudson)*
- **Menus grouped by the work people come to do.** Support (now with College
  counseling), Courses, Records (the year's plans and the registrar's pages) and
  a new Admin menu for the runbook, handing over work, the accounts check and
  the history of changes. Each person still sees only what they can open.
  *(Hudson)*
- **Little surprises.** Milestones on the year strip, two words in Find, a
  line when you finish something, a turn of the wordmark and a gentler "page
  not found". Quiet, rare, never on students' pages, and switched off in Your
  settings. *(Hudson)*
- **Tables on phones.** Wider tables become stacked rows (the student or
  course, then each value with its label), with a Sort menu; tables of counts
  wrap onto one line per row; columns that repeat what the rows say are left
  out. On larger screens, tables of a few counts are only as wide as they need
  to be. *(Hudson)*
- **Quieter zeros and shorter introductions.** A zero in a count is a dash
  (still read as 0), "Not given" reasons are drawn lighter, and long page
  introductions show one sentence with the rest behind "More about this". A
  tab row too wide for a phone fades at its edge. *(Hudson)*
- **The school's colour reaches every shade.** Selected toggles, initials,
  counts and the lines around them now follow the school colour instead of
  staying Insights blue, in light and dark. *(Hudson)*
- **The school's name for Insights is used in the wordmark and page titles,**
  not only in messages and calendar links. *(Hudson)*
- **Looking ahead, on the 4-year planner.** Next year's and the year after's
  sections and teachers by course and department, from students' plans (with
  students who haven't planned yet and expected new students estimated from
  their grade), using the Scheduler's section sizes where set; and, by class
  year, which graduation requirements plans don't cover yet. *(Hudson)*
- **Arrivals & exits over the years.** Mid-year arrivals and exits by school
  year, grade and reason. Checklists now take an optional reason. *(Hudson)*
- **Patterns, for the student support team.** Who's changing over the last
  two weeks (slipping or turning a corner, with the reasons, not a risk
  score); whether academic support, work recovery and support meetings were
  followed by better weeks; which courses generate the most support per ten
  students; and who has test accommodations but doesn't book them. Grades are
  worked out from Student support's read of Canvas and never kept.
  *(Hudson)*
- **Official notes from Blackbaud in support meetings (pilot).** Read from a
  Blackbaud advanced list, never stored: beside each student on the support
  meeting's agenda and on profiles, by kind (academic, behavior, learning
  support, kudos; medical always left out), each seen only by the people who
  should. A student joins the agenda when two or more teachers raise
  concerns within two weeks. Notes and kudos are still written in
  Blackbaud. *(Hudson)*
- **Accounts check, and one history of outside changes.** The accounts
  check compares Blackbaud's students and staff with their Canvas and
  Google Workspace accounts (read-only, with one delegated scope) and lists
  who's missing an account, whose is suspended, and accounts still active
  for people who've left. Changes in Canvas and Blackbaud lists every change
  Insights made in either, with who made it and from which part of
  Insights. *(Hudson)*
- **School-year runbook and handing over work.** The jobs that come round
  every year, with owners and dates: on owners' Home as they come due, in
  the summary email and on the year ribbon, done for this year and carried
  to the next (with a starter list for Insights' own yearly jobs). Hand over
  work moves what Insights has someone down for (advisees, Settings lists,
  support and recovery plans, absences, tests, asks, duties, letters if
  ticked, and Canvas courses) to a colleague, each ticked, with one-click
  undo that leaves anything changed since. *(Hudson)*
- **Support meetings and accommodations at the start of term.** The student
  support team's weekly agenda gathers itself (attendance lines reached,
  support check-ins due, new plans and accommodations, students added by
  hand or carried over); the team writes down decisions and asks a teacher
  or advisor to do something, which lands on their Home until they mark it
  done. Learning support chooses which differentiation tags are
  accommodations and starts a round: each teacher reads their classes'
  accommodations and ticks them as read, and a class whose accommodations
  change asks again. *(Hudson)*
- **Slack messages.** An Insights admin connects the school's Slack
  workspace in Settings (a Slack app made from a manifest Insights gives,
  and its bot token). Staff then get what reaches their notification bell as
  a Slack message too, or instead of email, as each chooses on Your
  settings. People are found in Slack by their email; students are never
  messaged. *(Hudson)*
- **Class times from Blackbaud, and calendar links.** With Blackbaud
  connected, Home's day sheet is laid out by your classes at their times,
  with who's away, accommodated tests and what's due set under each class,
  and the class in progress marked Now. A student's profile says where they
  are right now. Class times are read from Blackbaud's schedule for the next
  two weeks, at most every six hours. Everyone can make a private calendar
  link in Your settings and add it to Google Calendar: accommodated tests,
  students away, summatives due, the school's dates and (if chosen) class
  times. Student names stay out of the calendar unless you turn them on.
  *(Hudson)*
- **Fix: a page's row of views no longer covers its first line.** The
  sliding underline added in the last change knocked the row out of place
  on every page with views (Scope & sequence, Support, the Scheduler and
  others), so it sat lower than it should and hid the line beneath it. The
  quality checks now fail any page whose header or row of views is drawn
  over what follows. *(Hudson)*
- **Design: pages that remember and show what changed.** A list's find and
  sort are in the page's address, so Copy link opens exactly what you were
  looking at; Home offers to pick up where you left off. A change made
  anywhere updates Home, the notification bell and the year ribbon
  straight away. When new data arrives while you're pointing at a list,
  rows don't move under you: a pill offers the updates, and rows that
  changed glow briefly when they come in. Notes, check-ins and decisions
  you're typing are kept in your browser, and an empty box gets them back
  after a closed tab or a reload; a Scope & sequence course page's unsaved
  changes are offered back too. Ticked advisees stay ticked when a filter
  hides them, and the page says how many. Pointing at a student or plan
  loads its side panel before you click. While you're offline, changes
  wait and are sent when you're back. Motion answers what you did: a row's
  name carries into the side panel, Next and Previous turn the panel's
  page, tab underlines slide, numbers count to their new values, and
  finishing something on Home shows a check before the card folds away.
  None of it moves for people who've asked their device for less motion.
  Fixed along the way: on Home, putting away "absence plans to approve"
  also put away "accommodated tests need a time". *(Hudson)*

- **Design: Home as a day sheet, and margin notes.** Home opens with today:
  what's marked on the year (a break, exams, an event), who's away from
  your classes and until when, accommodated tests at their times (earlier
  ones fade as the day goes), and summatives due, beside what's waiting
  for you. Students see their own day. On wide screens, a part's help sits
  in a margin beside it instead of above it, in boxes across the new look
  and beside each part of Settings. *(Hudson)*

- **Design: the year ribbon and students' marks.** A strip of the school
  year's weeks sits under the menu bar on every page: each week shaded by
  how many summatives fall in it (every course for staff, a student's own
  for a student), with terms, breaks, exam weeks, events and today marked.
  Point at a week to see it; staff click one to open the Test & project
  calendar there. Insights admins mark breaks, exams and events under
  Settings, Dates on the year ribbon; terms come from Canvas when Insights
  reads it as someone who can see them. On a phone the ribbon says where
  the year is in words. Students now have the same mark everywhere they're
  listed: their initials, ringed red when flagged and amber when on a plan,
  and in Student support's side panel a small line of their term so far
  once it has been read. *(Hudson)*

- **Design: clearer pages.** Two typefaces, each with a job: a serif with
  optical sizes for page titles and the names of students, courses and
  colleges, and a sans with figures that line up for everything else, so
  section headings no longer compete with page titles. Long help text
  shows its first sentence, with the rest behind "More about this". What's
  asked of you gets a tinted band in the school's colour, which also runs
  along the top of every page; histories and earlier years are set quieter,
  without a box. Reading text keeps to a comfortable width. Settings lists
  each area's parts beside them on wide screens, a course page in Scope &
  sequence keeps its comments and history beside its units, and flagged
  students in Student support are marked along their row. *(Hudson)*

- **The new look: Settings.** Every area is rebuilt, and each has its own
  address (`/settings/planner`), so links and search results open the
  right part. Settings still save themselves a moment after a change, and
  when you leave the page; people lists save at once with Undo. Deleting
  former students' records asks first in a dialog. With Settings, every
  page Insights has now has a new look; the classic pages are kept.
  *(Hudson)*

- **The new look: Blackbaud.** The setup guide, Courses & rosters (compare,
  the list of changes with its filters, earlier compares, telling teachers,
  what can't be matched, and classes), End of term and Attendance are
  rebuilt, and look as before. Each tab has its own address. Making
  changes, undoing a run, disconnecting and turning on attendance ask
  first in a dialog. The classic page is kept. *(Hudson)*

- **The new look: Your settings, Usage and Canvas tools.** Your settings
  saves each choice as you make it and says so; switching between the new
  and classic look opens the page again in the one you chose. Canvas
  tools' check-up and Earlier courses for teachers each have their own
  address, and making fixes, undoing them and removing a teacher's access
  ask first in a dialog. The classic pages are kept. *(Hudson)*

- **The new look: Scope & sequence.** Every view is rebuilt: the overview,
  course pages and the page editor, vertical alignment, across departments,
  the timeline, connections, progress and documents, and the shared lists.
  Each view and course has its own address, so the back button and links
  work. The editor and the shared-list editors warn before you leave with
  changes unsaved, and removing a unit or merging items asks first in a
  dialog. The classic page is kept. *(Hudson)*

- **The new look: the 4-year planner.** The wall of courses, the next-year
  view (with its lines and drag to add), requirements, records, notes and
  setup are rebuilt, and they look as before. The plan view you choose
  (four years or next year) is remembered. The students list sorts,
  searches and remembers its filters, and approving several plans at once
  asks first in a dialog. Setup warns before you leave with changes
  unsaved. The classic page is kept. *(Hudson)*

- **The new look: Course evaluations.** Every view is rebuilt: answering
  (which warns before you leave a half-finished evaluation), a teacher's
  courses and results, and every reviewer view. A course to review opens
  beside the term's list, with what's waiting for you first. Faculty,
  Not done yet, Comments and Earlier terms remember their filters, and
  deleting a term needs DELETE typed on the page rather than in a pop-up.
  The charts and colors are the same as before. The classic page is kept.
  *(Hudson)*

- **The new look: Course catalog, the Test & project calendar, Course
  rollover and Course setup.** A day on the calendar opens beside it (with
  ↑ ↓ to the next day), and the weeks shown are in the address. Rollover's
  teacher choices save as they're picked and put themselves back if they
  don't. Course setup's reminders show every message in a dialog before
  anything is sent. Editors warn before you leave with changes unsaved.
  Every one keeps its classic page. *(Hudson)*

- **The new look: the support and records pages.** Student support, Work
  recovery, College counseling, Academic support, Arrivals & exits, Academic
  records and Class attendance are rebuilt in the new look. A student, a
  plan or a checklist opens beside its list (with ↑ ↓ to the next), or on
  its own page with the same address the classic page had. What you're
  asked to do comes first: a teacher's part of a recovery plan, an
  advisor's or teacher's input on a support plan, letters to answer. Ticks
  (a student's to-dos, a plan's steps, a checklist) show at once and put
  themselves back if they don't save; long forms warn before you leave with
  changes unsaved, and a student's questionnaire saves as they go. Filters
  are remembered, and Student support keeps its term. Every one keeps its
  classic page. *(Hudson)*

- **The new look: Home, Requests, Students and the course view.** Home's
  cards are put away from a menu, with Undo, and Home keeps itself current.
  In Requests each view has its own address, and a planned absence or a
  schedule change opens beside the list, with what you're asked to do first
  (approve, set new due dates, ask for changes); the whole-school list sorts
  and filters, remembers them, and deletes in bulk. Students opens a profile
  beside the list, wide enough for the term at a glance, or as a full page.
  The course view inside Canvas opens a student beside the class list with
  every grade, comment and the trend, and keeps its view, section or tag,
  kind of work and grading period in the address. Every one keeps its
  classic page. *(Hudson)*

- **The new look, starting with the Scheduler.** The Scheduler is rebuilt in
  React (with Radix for menus, dialogs and the side panel), the first page
  of a rebuild of every page. Opening a course, teacher, student or section
  shows it in a side panel beside the list, with ↑ ↓ to the next one; edits
  collect in a bar with Save (Ctrl S) and Discard, and leaving with unsaved
  changes asks; tables sort, find as you type and remember both; each view
  has its own address, so Back and links work. The look follows the
  school's choice (**Settings → Insights admins → The new look**, on by
  default) or each person's (**Your settings → Pages**, or **Switch to the
  classic look** under their initials). The classic pages stay, unchanged,
  and pages without a new look yet are as before. *(Hudson)*
- **Adjust a build by hand.** In a Scheduler build, drag a section to
  another block (**By teacher**) or students to another section of the same
  course (**Sections**), or move them from the side panel; **Not met** and a
  student's panel can put a student into a section. Every place a move could
  go says, while dragging, whether it can take it and why not; each move is
  checked against the build's setup, saved, and can be undone (Ctrl Z) and
  redone. The build's figures show what the changes did, and **Hand
  changes** lists them with who and when. *(Hudson)*
- **Upgrading:** the image now builds the new look with Node (in the
  Dockerfile), so nothing changes for `setup.py update` or Cloud Build. To
  run Insights from a checkout without Docker, run `npm ci && npm run build`
  in `frontend/` once (and after each update), or the classic pages show.
  *(Hudson)*

## v1.2.0 (2026-12-21)

Changes by Hudson.

### Upgrading

Everything below in one place; each entry also says what it needs.

- **Canvas, the LTI developer key:** open it (Admin → Developer Keys →
  Edit) and **Save**, so Canvas reads the configuration again: it adds the
  `canvas_tool_id` and `canvas_assignment_id` custom fields (links to pages,
  AI use disclosures) and the two AI use disclosure placements. With
  **Paste JSON**, paste the new output of `scripts/canvas_config.py` first.
- **Canvas, the API key, only if it enforces scopes:** add these, and to
  `API_SCOPES` (docs/SETUP.md has the full list):
  - Courses & rosters and End of term:
    `url:POST|/api/v1/accounts/:account_id/courses`,
    `url:PUT|/api/v1/courses/:id`, `url:DELETE|/api/v1/courses/:id`,
    `url:GET|/api/v1/accounts/:account_id/terms`,
    `url:POST|/api/v1/courses/:course_id/sections`,
    `url:PUT|/api/v1/sections/:id`, `url:DELETE|/api/v1/sections/:id`,
    `url:POST|/api/v1/sections/:section_id/enrollments`,
    `url:DELETE|/api/v1/courses/:course_id/enrollments/:id`,
    `url:PUT|/api/v1/courses/:course_id/enrollments/:id/reactivate`,
    `url:POST|/api/v1/accounts/:account_id/users`
  - Blueprints and copying content (Courses & rosters, Course rollover):
    `url:GET|/api/v1/courses/:course_id/blueprint_templates/:template_id/associated_courses`,
    `url:PUT|/api/v1/courses/:course_id/blueprint_templates/:template_id/update_associations`,
    `url:POST|/api/v1/courses/:course_id/blueprint_templates/:template_id/migrations`,
    `url:POST|/api/v1/courses/:course_id/content_migrations`,
    `url:GET|/api/v1/courses/:course_id/content_migrations/:id`
  - Course setup: `url:GET|/api/v1/courses/:course_id/pages`,
    `url:GET|/api/v1/courses/:course_id/settings`
  - Calendar invites: `url:POST|/api/v1/calendar_events`,
    `url:DELETE|/api/v1/calendar_events/:id`
- **Google Cloud:** to email teachers right away instead of in the summary,
  run `python3 scripts/setup.py notices` once.
- **Optional, Blackbaud:** to use Courses & rosters or Class attendance,
  connect Blackbaud (`python3 scripts/setup.py blackbaud`, then Academics →
  Blackbaud) and, for Class attendance, build the advanced list in
  docs/BLACKBAUD.md.
- **Settings → Insights admins → Setup check** afterwards says whether
  anything is still missing.

### Changes

- **Former students** (Settings → Insights admins) now also lists,
  downloads and deletes class attendance counts, arrivals and exits
  checklists, schedule change requests, AI use disclosures, and the
  student's own notifications and personal settings. Deleting the 4-year
  plan deletes these too, since the student then leaves the list. *(Hudson)*
- **Documentation** brought up to date: the README, How Insights works
  (with a section on the course view), and new guides for AI use
  disclosures. *(Hudson)*

- **AI use disclosures on assignments**: the school's AI use disclosure form
  inside Canvas. Teachers ask for it at the bottom of an assignment's Edit
  page (or several at once in Insights in the course); students fill it in at
  the bottom of the assignment, "no AI tools" or a row per tool, signed by
  typing their name, and can change it until it's graded. Each disclosure
  goes into SpeedGrader as a comment from the student. Insights in the course
  has an **AI disclosures** tab: who filled it in, who submitted without one,
  who hasn't submitted, what each wrote, and a reminder to those missing (a
  Canvas message from the teacher, previewed first). Students who submit
  without one get an email the next morning, once, if the school allows
  messages to students. Admins edit the form's wording in Settings → AI use
  disclosures. **Setup**: the LTI key gains two placements (assignment pages
  and their Edit pages): open the key in Canvas and Save so it reads the
  configuration again. No new API scopes. *(Hudson)*

- **Scores on the Grading tab**: each assignment gets a small chart of how
  the class did, how many scores fell in each 5% band (red below the
  school's low-grade line), with the median marked, on one scale for the
  whole table so assignments compare. Read from Canvas with the rest of the
  course; no names, and nothing kept. *(Hudson)*

- **Term at a glance** on student profiles: the term's weeks, with planned
  absences, work due each week that's now missing, the running grade and each
  week's graded work, and when support plans started or checked in, lined up
  so patterns show. Point at a week (or use the arrow keys) for its details,
  or show it as a table. Grades and missing work are read from Canvas as the
  person looking, each time, and never kept. *(Hudson)*

- **Settings save themselves**: no more Save buttons. A switch, choice or
  colour saves as soon as it's made; typing saves once you move on from that
  card, or leave the page; adding or removing a person saves at once, with an
  Undo. Each card's footer says what was saved, or what to fix. *(Hudson)*

- **Instant actions**: ticking a step (a course's setup checklist, a work
  recovery plan, an academic support plan, an arrival's checklist, Getting
  started) and putting a Home card away happen on screen at once, and Insights
  is told after. If it refuses, the change is put back and the reason shown.
  Undo on Home is instant too. *(Hudson)*
- **Pages that keep themselves current**: Home, Requests, Work recovery,
  Academic support, College counseling, Course evaluations, Arrivals & exits
  and Class attendance re-read their lists every minute and a half while open
  and in view, and when you come back to the tab, and redraw only if something
  changed. They wait while you type, have a menu open, have unsaved changes or
  an Undo showing; a page nobody has touched for 20 minutes stops until
  someone does. The bell's count updates every few minutes. *(Hudson)*

- **Design pass**: one type scale (seven sizes, where there were 23) and the
  serif for the heading of each part of a page, like a printed report.
  Settings cards have even margins, their Save button along the bottom edge,
  and fields sized to what goes in them. When the menu bar has more links
  than fit (teachers often do), the last ones move into a More menu instead
  of wrapping. "New" is a highlighter mark, and no longer stretches across a
  student's profile. The test & project calendar keeps empty days quiet and
  marks heavy days in red with their count; on a phone it scrolls sideways.
  Tick-box columns are as narrow as the box, and dates read "Nov 24" or
  "today at 7:05 AM" instead of 2026-11-24. *(Hudson)*

- **Polish**: the menu bar's icons (notifications, refresh, copy link,
  settings) sit together so it stays on one line; waiting badges get a
  drawn dot; cards lift slightly under the pointer; content arrives with a
  short fade (off when your device asks for less motion); softer sheets,
  aligned numbers, and one feel for buttons. *(Hudson)*

- **Notifications** (the bell in the menu bar): every notice Insights sent
  you, with unread ones counted, read when you open it. **New since your
  last visit**: Home cards and student profiles mark what's new since you
  last looked. *(Hudson)*

- **Faster**: stylesheets and scripts are cached by browsers until they
  change (instead of being checked on every page), and pages, data, styles
  and scripts are compressed (about a fifth of the size). *(Hudson)*
- **Quality checks** in CI: every demo page at desktop and phone width is
  checked for accessibility problems (axe-core), browser errors, and pages
  wider than a phone, with screenshots kept for each run
  (`scripts/quality.py`). Fixed what it found: an unnamed progress bar, sort
  state on the wrong element, keyboard access to tables that scroll
  sideways, checkboxes inside folding headings (course catalog), and
  calendar buttons whose spoken name didn't match their text. *(Hudson)*

- **Printing and Settings**: every page prints with the school's
  letterhead and without controls (quick jump: Print this page). Settings
  has a search box across every area, and admins see every change in one
  list. *(Hudson)*

- **Tables and phones**: sort any results table by any column; on phones,
  rows become cards, the menu is one swipeable row, and a tab bar has Home,
  Find, Requests and You. Loading shows the page's shape; "2 hours ago"
  times; notes can offer Undo. *(Hudson)*

- **Home**: today's date with what's due, pinned pages, **New in Insights**
  (what changed lately, once), and a **⋯** menu on each card to mark it
  done, snooze it, or say it's not yours, with Undo. Cards come back when
  they change. *(Hudson)*

- **Quick jump** (Ctrl+K / ⌘K, or the menu bar's search box): any page,
  student, common action, pinned page or recent page. Pin pages to Home;
  choose the page Insights opens on (Your settings). The menu is now
  **Support**, **Courses** and **Records**. *(Hudson)*

- **Your settings** (your initials, top right): light, dark or your device's
  colours; larger text; compact lists; the summary email and guides. Across
  Insights: named colours instead of ~150 typed-in ones, status badges with
  an icon as well as a colour, stronger focus outlines, reduced motion when
  your device asks, and a favicon (the school's logo if set). *(Hudson)*

- **Course catalog** (Academics menu): the program of studies from the
  4-year planner's course list and Scope & sequence descriptions and units.
  A print-ready page (save as PDF) with the school's look, and an optional
  public link for families that shows only the catalog. *(Hudson)*

- **New staff onboarding** in Arrivals & exits: a checklist for each
  teacher or staff member joining, with what Insights sees in Canvas
  (account, courses, earlier-course access, course setup progress), a
  mentor, sign-offs, and 30/60/90-day check-ins that remind the mentor on
  Home. *(Hudson)*

- **Test & project calendar** (Academics menu, all staff): major work
  (summative, as Insights already marks it) due each school day by class
  year, the days students have three or more, and **Try a date** to check a
  due date before setting it. Read from Canvas every 12 hours by someone with
  an account-wide sign-in; keeps assignment names, dates and enrollments, no
  grades. No new Canvas scopes. *(Hudson)*

- **Course setup** (Academics menu, and **Setup** in each course's
  Insights): the school's checklist for getting a course ready. Insights
  checks what it can in Canvas with the teacher's sign-in (syllabus, home
  page, a published module, grading scheme, weights, published) and
  teachers tick the rest, with help and a link to where to do each. With a
  date, the tab opens first and Home lists courses with items left. Admins
  see every course's progress and can remind teachers (a preview first).
  No new Canvas scopes. *(Hudson)*

- **Course rollover** (Academics menu): every course of a year with what it
  has and what it'll start with. Teachers can choose (last year's course,
  one of their own, or nothing), with **Ask teachers first** so Courses &
  rosters leaves new courses empty until they do. Every copy, including
  Courses & rosters', now moves due dates to the new course's dates, and is
  followed to done or failed. Rollover never creates courses or changes
  enrollments, and copies only into empty courses.

  **Upgrading:** if the API key enforces scopes, add
  `url:GET|/api/v1/courses/:course_id/content_migrations/:id`. *(Hudson)*

- **Class attendance** (Support menu): each student's absences and tardies
  in each class this year, read from a Blackbaud advanced list, with watch
  and alert lines for each term (full-year terms start at twice the school's)
  and for any class. Excused absences count or not; tardies can add up to an
  absence. A student reaching a line shows on their advisor's Home, in the
  summary email, on Home for the new **Attendance alerts** people, and on
  their profile. Only counts are kept, not the days.

  **Upgrading:** build the advanced list in Blackbaud (BLACKBAUD.md, "A list
  for class attendance") and choose it on Class attendance → Setup. Name the
  Attendance alerts people on Settings → Insights admins. *(Hudson)*

- **Canvas tools** (Academics menu), for whoever looks after Canvas:
  - **Earlier courses for teachers.** Find a teacher and Insights suggests
    earlier years' Canvas courses with the same codes as what they teach
    now; give access until a date, even to courses that have ended (a
    section of its own whose dates override the course's). Teachers can ask
    from their Scope & sequence page; requests show on Home.
  - **Check-up.** One button reads every course and lists what needs
    tidying, with why: unpublished courses whose term has started, long-ended
    courses still open to students, courses with no teacher, courses in the
    Default Term, people who are both student and teacher in a course, and
    empty courses. Tick the fixes; Insights makes them, and Undo reverses
    them.
  - Fixed: End of term didn't list unpublished courses, because Canvas
    calls them "unpublished", not "created" or "claimed".

  **Upgrading:** if the API key enforces scopes, add
  `url:DELETE|/api/v1/sections/:id` and `url:DELETE|/api/v1/courses/:id`.
  Name who uses Canvas tools on Settings → Insights admins. *(Hudson)*

- **Academic records** (Academics menu), for the registrar and academic
  dean: a **graduation audit** that counts each student's 4-year plan with
  Blackbaud's transcript grades (failed and no-credit courses stop counting,
  summer and transfer credit is added); a **course request window** whose
  deadline students see on their plan and Home, with where every plan stands,
  reminders and a CSV; and **academic standing** lists (honors, high honors,
  probation, students to watch) from the school's rules. Grades are read from
  Blackbaud advanced lists when someone runs them and never stored.
  **Upgrading:** to use the audit and standing, make the two lists in
  Blackbaud (docs/BLACKBAUD.md) and choose them on Academic records → Setup.
  *(Hudson)*

- **Arrivals & exits** (Academics menu): one checklist for each student who
  joins or leaves partway through the year, for the registrar and academic
  dean (named on Settings → Insights admins → Arrivals and exits). Arriving:
  their Canvas classes from the newest Courses & rosters compare, made from
  the checklist; advisor; accommodations; transfer credit; work recovery;
  telling teachers. Leaving: their Canvas enrollments made inactive (after a
  look, never deleted), open plans and upcoming requests, telling their
  advisor, records sent. Steps Insights can see tick themselves off.
  **Upgrading:** name who handles them on the Settings page. *(Hudson)*

- **Guides on involved pages.** Courses & rosters, the Scheduler, writing a
  Scope & sequence page, exploring the curriculum, and starting academic
  support or work recovery plans now have a step-by-step guide that opens the
  right view, outlines what to click, and moves on as you go. It starts by
  itself the first time someone opens the page; **Guide** at the top starts
  it again. Each person turns guides on or off there or on Home.
  **Upgrading:** nothing to do. *(Hudson)*

- **Your school's look, and getting started.** Upload your school's logo
  (or give its web address) and choose its color on **Settings → Insights
  admins → Logo and color**: they show on every page, the documents Scope &
  sequence prints, and the emails Insights sends (now with an HTML version).
  A color too light for white text is refused, with the nearest darker shade
  suggested. **Getting started**, at the top of the same page, walks a new
  school through setup in order and ticks steps off as they're done; Home
  nudges Insights admins until it's finished. The setup script now points
  there. **Upgrading:** nothing to do; pages look the same until a logo or
  color is set. *(Hudson)*

- Scope & sequence: **documents from Canvas, a timeline, and connections.**
  - **Documents.** Insights now collects the links to Google Docs, Slides,
    Sheets, Forms and Drive folders in each course's Canvas modules,
    assignment instructions, pages and syllabus (links only, never contents).
    Each unit has a **Documents** field: pick from those, grouped by module
    with the unit's own module first, or paste any link. Units started from
    Canvas modules bring their module's documents. A document linked in two
    courses connects them.
  - **Drive titles** (optional): with them on, documents show their real
    titles, who can open them, and what's in a linked folder, read from
    Drive as the teacher looking (read-only metadata scope, never contents).
  - **Timeline:** every summative on its due date, by grade, department or
    course, with busy weeks shaded and called out, and units spanning their
    example summatives. Also as a list by week.
  - **Connections:** start from a course, a skill or theme, or a document,
    see what it's tied to and what's tied to those, and click through.
  - A developer key without a scope no longer signs the person out of
    Canvas (Canvas's "insufficient scopes" was read as a bad token).

  **Upgrading:** add `url:GET|/api/v1/courses/:course_id/pages` to the API
  developer key if it enforces scopes (without it, links on pages are
  skipped). Documents appear as each course's summatives are next read.
  Drive titles are off until you follow docs/SETUP.md, "Drive titles". *(Hudson)*

- **Asked of you, first, everywhere.** Wherever someone is asked to add to or
  decide on something, what *they* are asked to do now sits at the top in an
  **Asked of you** panel, apart from the full record below (which is for
  reading): academic support plans (advisor input, class input, your steps,
  a student's reflection), work recovery and absence plans (your class),
  schedule changes (your approval, or making it in Blackbaud), 4-year plans
  (the advisor's decision, no longer at the bottom of the year), letter
  requests, course evaluations to review, and Scope & sequence (your
  courses' pages, and pages to review). Lists put what's waiting on you
  first the same way. Also: an absence plan's class card no longer runs off
  a phone screen, and a schedule change's details have their padding back.
  *(Hudson)*

- Academic support: **advisors give input.** A plan's **Input** section now
  has an **Advisor** box the student's advisor can write in any time (the
  team sees it; the student doesn't). Also fixed: an advisor who also
  teaches the student couldn't write the input asked for their class, only
  a note. *(Hudson)*

- Requests: **test accommodations can come from Canvas differentiation tags.**
  In Settings → Requests, whoever manages Requests ticks the tags that mean
  a test accommodation (the rest never appear) and chooses which
  accommodation each counts as (or makes it a new one). A student booking a
  test then sees only the accommodations their tags give them, from any of
  their courses, already ticked; with none on file they're told to talk to
  the academic support team instead of seeing a form. Canvas hides tags from
  students, so Insights writes them down whenever staff open Student support,
  and Settings says when that was. Until the first read, students choose
  from the tagged accommodations and their teacher sees "check they're on
  file". Choosing no tags keeps today's whole list. *(Hudson)*

- **Report card readiness.** Since grades don't flow from Canvas to
  Blackbaud, a check that each Canvas gradebook is finished before grades
  are copied. For a grading period (by default one that just ended, or the
  one in progress) it lists work turned in but not graded, past due with no
  score, graded but not posted to students, and unpublished assignments that
  would count; plus, worth a look, grades given after the period ended and
  work with no due date. Teachers get a **Report cards** tab on their course
  page; academic leads get **Student support → Report cards** for every
  course, with a ready count, filters, sorting and a copyable list by
  teacher. Read-only; it uses the course data Insights already reads (plus
  whether an assignment counts toward the grade and whether a grade is
  posted). *(Hudson)*

- **Schedule changes (drop/add)** in Requests. A student asks to drop
  classes and/or add courses (from the school's course list, or typed), and
  says why. The teachers of each class they'd drop and their advisor approve
  or decline (with a note); then whoever processes schedule changes (Settings
  → Requests) makes it in Blackbaud and marks it done, or declines it. The
  student hears at each step, approvers hear when it's done, and the daily
  summary lists what's waiting. Insights doesn't change Canvas or Blackbaud:
  Courses & rosters picks the change up at its next compare. It's on once
  someone is named to process them; the demo names Taylor and has one
  waiting. *(Hudson)*

- **End of term** (Blackbaud → End of term, for the Courses & rosters
  people). Two checks in Canvas: courses whose own end date has passed but
  that students can still use (they don't keep to their dates), which
  **Close** makes read-only for students; and next term's courses that are
  unpublished, have no teacher or students, or have nothing in them yet,
  which **Publish** publishes (the rest point to Courses & rosters). Ticked,
  previewed, with progress, and undoable. Courses are never concluded, since
  Canvas doesn't restore enrollments when a course is unconcluded. The demo
  has a fall course to close and two spring courses to publish. *(Hudson)*

- Scheduler: files ready for Blackbaud's Data import. The Export tab can set
  each file to a Blackbaud layout in one click (sections by course code, with
  or without blocks and a schedule set; enrollments by host ID), and **Ready
  for Blackbaud?** on a build lists what would stop the import: missing host
  IDs or course codes, repeated section identifiers, empty settings, and,
  when Blackbaud is connected (read only), a school year, level, term name or
  course code Blackbaud doesn't have. Insights still writes nothing to
  Blackbaud. *(Hudson)*

- Courses & rosters: more ways to narrow a long compare. Find a student,
  teacher or course; show changes not made yet, ticked, not ticked, that
  didn't work, or done; and, from the second compare of a year, only what's
  new since the last one (marked **New**). Each class has a tick box for its
  shown changes and folds away. **Untick everything** and **Back to the usual
  ticks** work whatever the filters show. "Can't be matched" is grouped
  (students, teachers, setup), searchable and copyable, and Classes can show
  only linked, suggested or not-yet-in-Canvas classes. The demo now has a
  student and a teacher that can't be matched. *(Hudson)*

- Clearer saving, waiting and lists, on every page.
  - **Saving:** after an edit whose Save button is out of sight (at the foot
    of a long page, say), a bar at the bottom of the screen says what isn't
    saved yet ("Not saved yet: Hours and class years", "Not sent yet" for
    evaluations) and offers that section's own button, or **Show me**.
    Afterwards it says "Saved 4:05 PM", or why it didn't save. Fields that
    save themselves (questionnaires as you type, a class's section on
    Courses & rosters) show a brief "Saved" too. Leaving a page, or following
    a link, with unsaved changes asks first. Filters and row pickers don't
    count as changes.
  - **Waiting:** a thin bar along the top while Insights waits on the server,
    and a "Still working…" note when it takes more than a few seconds.
    Applying changes on Courses & rosters shows a progress bar, undoing one
    counts down, and a Scheduler build fills a bar as it runs.
  - **Lists:** click a column heading to sort (again to reverse) on Academic
    support's plans, the 4-year planner's students, College counseling's
    students, the Scheduler's seats, students and build results, Scope &
    sequence progress, evaluations still missing and earlier terms,
    Settings' advisors, and Courses & rosters' classes. Several also get a
    find box. A sort or search stays put when the list redraws.
  - **Select all respects what's shown:** on Requests and Settings'
    advisors, a selection a filter hides drops out, so a bulk delete or
    advisor change never reaches rows you can't see. The 4-year planner's
    approve list gains "select every plan shown". On Courses & rosters, where
    a kind filter is only a view, the apply bar says how many ticked changes
    the filter hides. *(Hudson)*

- Blackbaud: students now match when Canvas's SIS user IDs are Blackbaud
  **host IDs** (or student IDs). Insights read them from Blackbaud's plain
  user list, which leaves both out, so no student matched; it now reads the
  extended user list, which has them. IDs also match ignoring spaces, case and
  leading zeros; "Canvas's SIS user IDs are" can now be student IDs too; and a
  compare where fewer than half the students match says so. The Contact Card
  Manager role is no longer needed (SKY API Data Sync is enough), and Check
  access counts students with host and student IDs. *(Hudson)*

- Blackbaud: recording planned absences in Blackbaud's attendance is **off
  unless an Insights admin turns it on** (Blackbaud → Setup, step 10). While
  it's off, nobody sees the Attendance tab and Insights refuses to send an
  attendance record. A planned absence in Insights is for teachers to plan
  around; families still report absences to Blackbaud the usual way.
  **Upgrading:** nothing to do; it starts off. *(Hudson)*

- UI/UX fixes across today's changes. Academic support: a student's plan no
  longer sends the meeting notes to the student's browser (the page never
  showed them, but they were in the data); teachers and advisors see the
  meeting as plain text instead of greyed-out fields; the quick-note box says
  its detail goes with the button you pick. Blackbaud Setup remembers the last
  "Check access" (when, who, whether it worked), so that step shows as done;
  the blueprint list wraps on a phone. Scheduler: Versions says what it will
  show before anything is saved; number columns line up with their headers;
  long buttons wrap on a phone. Everywhere: the Academics and Support menus
  fit a phone screen and sit above the search box, plain dropdowns look like
  fields, and grey text is a shade darker to meet contrast guidelines. The
  4-year plan footer no longer speaks to students on staff pages. *(Hudson)*

- Courses & rosters: new courses can be **ready for teachers**. Setup
  chooses **blueprints** by course code or name (new courses get a "Link to
  the blueprint" change; syncing is a separate, unticked change, since it
  reaches every linked course), **copying last year's course** with the same
  code into a new one (the change names the source), and **term dates** for
  one-term courses. After applying, **Tell teachers their courses are ready**
  previews and sends one message per teacher with links to their new
  courses and where the content came from. **Upgrading:** if your Canvas
  developer key enforces scopes, add the blueprint and content-copy scopes in
  docs/SETUP.md (Blackbaud → Setup lists any missing). *(Hudson)*

- Scheduler: **versions and drafts**. Every save keeps a version (restore any
  of them; the one replaced is kept too). **Make a draft** copies the year
  to try something in (a purple bar says you're in it); setup, students,
  builds and exports then use the draft and the main schedule is untouched.
  **Versions** has a timeline of the main schedule, drafts branching off and
  merging back, and builds on the version they came from. **Compare** any
  two of the main schedule, a draft, a version or a build: what changed,
  field by field, and for builds the totals, the master grid with moved
  sections marked, and whose schedule changed. **Merge into main** lists the
  draft's changes to tick; anything the main schedule also changed is a
  conflict and keeps the main schedule's unless ticked. Builds made in a
  draft never count for the 4-year plan check. **Upgrading:** none; the first
  save after deploying starts each year's history. *(Hudson)*

- New **Blackbaud** page (Academics > Blackbaud), optional, with a
  step-by-step **Setup** guide in Insights: what to register in SKY
  Developer (with the values to copy), the subscription key, allowing the
  app in the school's Blackbaud, the roles for an account made for Insights,
  **Connect**, **Check access**, and the school's choices (levels, which
  Canvas term each Blackbaud term goes in, names for new courses and
  sections). Then:
  **Courses & rosters** compares Canvas's courses, sections and class lists
  with Blackbaud's classes and lists what differs: new courses and sections,
  students and teachers to add, links to sections uploaded by hand, and
  students no longer in a class. Nothing changes until someone ticks changes
  and applies them, as themselves in Canvas; removing a student only makes
  the enrollment inactive, and a run can be undone. Nothing is ever deleted
  in Canvas, and nothing runs on a schedule (Home says when Blackbaud's
  rosters changed since the last compare). An alternative to the paid
  integration and to uploading SIS files by hand.
  **Attendance:** planned absences can be recorded in Blackbaud's attendance,
  one record each, shown before it's sent, with the recorder's own Blackbaud
  sign-in. That is the only change Insights makes in Blackbaud; the school's
  connection can only read (a test checks).
  Also: **Read advisories from Blackbaud** for the planner's advisees, the
  Scheduler's **Fill in IDs and codes from Blackbaud**, and students' IDs
  filled in from Canvas's SIS IDs when plans are brought into the Scheduler.
  **Upgrading:** none unless you use it. To use it, see docs/BLACKBAUD.md
  (`python3 scripts/setup.py blackbaud`); if your Canvas developer key
  enforces scopes, add the Courses & rosters scopes in docs/SETUP.md.
  *(Hudson)*

- 4-year plan and Scheduler: advisors can check a plan (a sample plan for a
  transfer family, or a student's) against next year's schedule with **Does
  the 2027-28 plan fit the schedule?** It shows each course's block, section,
  teacher, room and seats left; for anything that can't fit, why, and what in
  the same subject fits instead. And plans brought into the Scheduler now come
  in with academic-core courses required and the rest as electives, so
  electives give way first. *(Hudson, suggested by CjO)*

- Work recovery and planned absences: a new due date set through Insights
  now lands at the course's **default due time in Canvas** (9:00 AM, say)
  instead of 11:59 PM. Work recovery shows the time beside the date; for an
  absence, the time starts at that default and can be changed.
  **Upgrading:** if your Canvas developer key enforces scopes, add
  `url:GET|/api/v1/courses/:course_id/settings` to it (docs/SETUP.md);
  without it, new due dates stay at 11:59 PM. *(Hudson, suggested by a
  teacher)*

- New **Scheduler** (Academics > Scheduler): builds next year's master
  schedule from students' requests. Set up blocks, rooms, teachers (sections,
  blocks they can't teach or would like free), courses (sections, seats,
  blocks they must or should meet in, lab rooms) and rules, plus study hall
  supervision. Requests come from approved 4-year plans, a CSV from the SIS
  (incoming students not yet in Canvas, or requests made there), or by hand,
  with alternates. One build places sections, teachers, students, study hall
  and rooms together to meet as many requests as possible, shows the master
  grid, every student's schedule and why any request wasn't met, and exports
  sections, enrollments and course requests as CSVs with the SIS's column
  names. Only the people named for Scheduler on Settings, and admins, see it.
  **Upgrading:** none (the new `scipy` requirement installs with the deploy).
  *(Hudson)*

- Planned absences and work recovery: when a teacher approves their part of
  an absence plan or fills in their part of a recovery plan, Insights keeps
  the Canvas work it showed them. If Canvas changes afterwards (a new
  assignment in those dates, a due date moved, an assignment deleted), the
  teacher sees **Canvas changed** on Home, on the plan and in their summary
  email, with what changed, until they update their part or choose **Mark as
  reviewed**. Insights checks when teachers open it, a few parts at a time.
  *(Hudson, suggested by teachers)*

- 4-year plan: sample plans now **fill themselves in**. From what's been
  recorded or planned so far, each later year gets the usual next course in
  each subject, marked *Suggested*. Change any year and the suggestions after
  it are redone; a removed suggestion stays removed. Transfer and other credit
  can name **Same as our course**, so what comes next follows from it (for
  real students too). *(Hudson, suggested by CjO)*

- Academic support: a student's current teachers now read their whole plan
  (never the family log or the team's notes on causes), listed under **Your
  students**, and teachers, the advisor and the team can add quick notes like
  **Came to office hours** or **Caught up on work**. The student doesn't see
  the notes. Schools can turn teacher access off on Settings → Academic
  support. *(Hudson, suggested by teachers)*

- 4-year plan: **Sample plans**, for showing a family (a possible transfer,
  say) what the years could look like. Advisors make one with a name, the
  grade they'd join in and a class year, record courses taken elsewhere as
  transfer credit, and plan each year. Samples aren't anyone's: they're never
  sent, approved or counted with students, and every advisor can see them.
  *(Hudson, suggested by CjO)*

- Fixed: **Remind** on a work recovery plan (and other messages) could fail
  with an error when Canvas refused the message. Canvas's answer is now read
  in every shape it comes in, and a message Canvas refuses in a class's
  context (a coordinator writing about a class they don't teach) is sent
  again without one. *(Hudson)*

- When Google refuses domain-wide delegation, the error now names the
  service account, the address it tried to act as and the scope, instead of
  always saying "the calendar organizer". *(Hudson)*

- Setup check: the nightly job line now names the step that failed and why,
  a new **Sending email** line shows when Gmail refuses mail (usually missing
  Gmail delegation, with the fix), and **Summary email** no longer says "Off"
  when it's being sent from the calendar organizer. While Gmail is failing,
  teachers get Canvas messages instead of emails that can't go out, and one
  failed summary email no longer stops the rest. *(Hudson)*

- Scope & sequence no longer calls itself "the map" anywhere on its pages,
  in Settings or in the guides, since "curriculum map" is a different
  document at some schools. **Take off the map** is now **Remove from**
  (the year). *(Hudson, suggested by Kelsey)*

- Teachers, advisors and counselors now get an **email** right away when
  something needs them (a planned absence, a test time, a work recovery plan,
  input on a support plan, a letter request, a 4-year plan), instead of a
  Canvas message, which many schools don't check. Replies go to the person
  who asked. It comes from the summary email's sender; people Insights
  doesn't have an address for yet (they haven't opened it) still get a
  Canvas message, as do students. The setup check shows whether emails are
  going out. *(Hudson, suggested by Kelsey)*

- Scope & sequence: curriculum leads can paste the course descriptions the
  school already publishes (Shared lists → Courses), from a spreadsheet or a
  CSV export. A course page without a description starts from it, the course
  page shows it until the page has its own, and the course guide uses it.
  Teachers can switch back to it with **Use the catalog description**.
  *(Hudson, suggested by CjO)*

- Work recovery: starting a plan can't make duplicates (a retry or double
  click gives back the same plan), and messaging teachers is its own step, so
  a slow Canvas no longer makes a started plan look like it failed. Courses
  Canvas listed without a teacher get their teachers from the course, and the
  plan shows which teachers were messaged, with **Message N teachers not
  messaged yet**. Layout fixes: aligned teacher and status columns, more room
  around fields, and added items look like Canvas ones. *(Hudson, from Nance
  and teachers)*

- A dropped connection or slow answer from Canvas no longer shows a server
  error: reads are tried again, and if Canvas still can't be reached the page
  says so and to try again. Changes in Canvas aren't repeated, since they
  may have gone through. *(Hudson)*

- Course evaluations: scheduling a second section no longer replaces the
  first. Each section keeps its own time; moving or cancelling one leaves
  the others as they are. *(Hudson)*

- Course evaluations, make-up: Home counted courses a student wasn't in
  (such as another section's Canvas course), so it could say "2 to finish"
  when the page listed 1. Make-up now goes only to students on that
  course's class list, everywhere. *(Hudson)*

- Course evaluations, make-up: courses whose results are already shared
  still take make-up answers, which join the results the teacher sees.
  *(Hudson)*

- Course evaluations, make-up: a course opened by section now offers the
  make-up even when its saved class list doesn't record sections (lists kept
  before sections were); Insights asks Canvas which section the student is
  in. *(Hudson)*

- Course evaluations, make-up: a course opened by section joins the make-up
  as soon as a student's own section closes. Not done yet marks each
  student who can make up a course now, and after the first message offers
  **Message N new students** (only those not messaged yet) or all again.
  *(Hudson)*

- Academic support: students keep Academic support in their menu while
  they have a shared plan, even with nothing left to do (it used to vanish
  once the reflection and steps were done), and Home shows their next
  check-in, office hours or tutoring in the coming week. *(Hudson)*

- Academic support: plans stay hidden from the student until the team
  chooses **Share with the student**. Procedures say when and where. The team
  sets times (check-ins, office hours, tutoring; once or weekly) that go on
  the student's Canvas Calendar, and Google Calendar where it's set up.
  Students see their times and the late and missing counts at each check-in,
  with an optional note for them. *(Hudson, suggested by the Academic Dean)*

- Scope & sequence: shared lists can be searched and sorted (A to Z, most
  used first, not used first), with a count of items and how many aren't
  used yet. Hover over an item's unit count to see which courses use it,
  and **Use this order** saves a sort as the list's order. *(Hudson)*

- Scope & sequence: the course description no longer asks for two or three
  sentences. Teachers can paste the course's existing description, and the
  box is taller. *(Hudson, suggested by CjO)*

- The Curriculum map is now called Scope & sequence. Each course's own
  scope and sequence is now its unit plan (the download is Unit plans), and
  the first tab is Overview. Links and settings are unchanged. *(Hudson)*

- Curriculum map: a review record. Every review, send-back and change after
  review is kept for good, by course and school year: a table on Progress
  and documents, a Review history on each course page, and a Course review
  record to download with the self-study documents. *(Hudson, suggested by Tim)*
- 4-year planner: the **academic core** (English, language, math, science
  and history by default; ticked on Setup) comes first in every year, in
  Graduation requirements and in the next-year view. Art, PE, health,
  service hours and the rest show apart, below it. *(Tim, suggested by CjO)*
- 4-year planner: courses taken **before joining** (ticked on the Setup course
  list, such as Algebra 1) are never offered to plan and earn no credit, but
  count as taken, so the course after them shows as the next step. *(Tim, suggested by CjO)*

### Upgrading

- Canvas: if your API key enforces scopes, add
  `url:POST|/api/v1/calendar_events` and
  `url:DELETE|/api/v1/calendar_events/:id` (to the key and to `API_SCOPES`
  in `deploy/env.yaml`) so academic support times reach Canvas Calendar.
- Google Cloud: to email teachers right away, add the notices job once:
  `python3 scripts/setup.py notices` in Cloud Shell (or the commands in
  docs/SETUP.md, Nightly job). It needs the summary email's sender
  (`REMINDER_SENDER` or `CALENDAR_ORGANIZER`) and Gmail delegation. Until
  then teachers keep getting Canvas messages.

## v1.1.0 (2026-12-04)

Changes by Hudson.

- **Course evaluations:** open a Canvas course one section at a time (teachers,
  and reviewers opening for a teacher); results stay one set for the course.
  A **make-up period**: reviewers choose a last day, and students who missed
  an evaluation in class answer it on their own (it's on their Home), with an
  optional Canvas message to them. No teacher reopens anything.
- **Curriculum map:** curriculum leads review course pages (Reviewed, or sent
  back with a comment; changing a reviewed page sends it back for review),
  shown on leads' Home and at the top of Progress and documents. The course
  guide shows each department's pathway step by step, using the 4-year
  planner's "Comes after" codes or the number in each code. The self-study
  Download buttons work inside Canvas.
- **Deploying:** `python3 scripts/setup.py autodeploy` makes a Cloud Build
  trigger that deploys each new release from GitHub (or each change to main),
  using `deploy/cloudbuild.yaml`. The setup script also lets Cloud Build build
  in new projects, which used to fail with "the default service account is
  missing required IAM permissions".

### Upgrading

- For the course guide's pathways to match your courses, set "Comes after"
  for any course whose code number doesn't show its order (Settings → 4-year
  plan → course list).

## v1.0.0 (2026-12-01)

By Hudson.

First release shared with other schools. Course views, Student support,
Requests, Home, student profiles, work recovery, academic support plans,
the 4-year planner, college counseling, course evaluations, the curriculum
map, Settings, the nightly job (summary email, clean-up, BigQuery export),
usage counts and former-student clean-up, and a setup check
(Settings → Insights admins) that checks Canvas, storage and the nightly job
and says how to fix what isn't right. `scripts/setup.py` (with an Open in
Cloud Shell button and guide) sets up a new copy or updates one.
To try it first: the demo, in GitHub Codespaces or on your own computer, and
a screenshot tour ([Trying the demo](docs/DEMO.md)).

**Upgrading** (from an earlier, unreleased copy):

- Canvas API scopes: if your API key enforces scopes, add
  `url:GET|/api/v1/courses/:course_id/modules` and
  `url:GET|/api/v1/courses/:course_id/modules/:module_id/items` (Start units
  from Canvas modules), and check the full list in docs/SETUP.md.
- Copy link: re-save the LTI developer key in Canvas (or re-enter its config
  URL) so Canvas sends the new `canvas_tool_id` custom field, or paste the
  Insights link under Settings → Insights admins → Links to pages.
- School choices belong in Insights: run the setup check and choose **Keep in
  Insights** to copy any choices kept only in `deploy/env.yaml`
  (`SCHOOL_PROFILE`, `SCHOOL_SETTINGS`) or a profile file into Insights'
  own settings. The school's name, time zone and school-year start are now
  on Settings → Insights admins. Profiles are no longer in the shared code.
