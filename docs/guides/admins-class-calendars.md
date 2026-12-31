# Admins: class calendars, everyone's classes in Google Calendar

**Admin → Class calendars** puts every teacher's and student's classes from
Blackbaud into their own Google Calendar, colour-coded, and keeps them up to
date. It replaces a script that makes the events itself: the work runs in
Google Cloud, many calendars at a time, and only touches what changed.

- **Try it on one person first.** Type a school email and choose **Show
  their classes**: Insights reads Blackbaud now and lists the classes, times,
  rooms and colours they'd get, without touching Google. **Put these in their
  calendar now** makes them in that person's calendar while you wait. Try it
  on yourself.
- **Setup.** Switch on **Keep everyone's classes in their Google Calendar**,
  choose teachers, students or both, which of Academics, Activities and
  Advisory to include (Lunch, Clubs and Assembly are usually activities),
  anyone to leave out, and the last day (June 30 of the school year unless
  you say otherwise).
- **Events.** **A series each month** makes a class that meets at the same
  time and room through a month one calendar event with its other days added
  (rotating schedules work; there's no weekly pattern needed). That keeps a
  student's year to about a hundred events instead of a thousand, which is
  what makes the first run take minutes rather than hours. **One event per
  meeting** is there if you'd rather. The title is the section's name in
  Blackbaud (or the course, or course and section; the block too if you
  like); reminders are off unless you turn on each person's own. Events
  with **Shown as free time** words (lunch, community time, clubs, ASB)
  don't make people look busy, and students' classes are free time unless
  you untick it.
- **Replacing the old sync.** **Replace the events the school's old sync
  script made** takes out, from this month on, only the events that script
  marked as its own (`hubSource` "hub"), as Insights puts each person's in,
  so nobody sees everything twice.
- **Colours.** Each course gets one of Google Calendar's eleven colours,
  picked from its name so it stays the same. **Colour rules** come first,
  top to bottom: an event whose block, title or course has the text, or
  whose course code starts with it, gets the rule's colour. Put the
  exceptions first (ASB and Class Meeting yellow, above Block 4 orange). A
  rule can have the school's **own colour** (DTS teal #006272, orange
  #FF6A13): Insights adds it to each calendar as a custom event label, and
  uses the rule's Google colour where Google won't. Or choose one colour for
  every class.

**Checking Blackbaud.** Blackbaud's list of meetings can leave some out,
especially from requests for several days or offering types at once. So
Insights asks for one day of one type at a time, then checks the meetings
against the rosters and the Academic Master Schedule: a section's block (from
its roster), and that block's times each day between its students' first
enrolment and last departure, say which meetings it should have, and missing
ones are added back. When something doesn't add up (a section meeting in a
block the Master Schedule has no times for, say), **Stop and change nothing**
leaves every calendar as it is and lists what to look at; **Note it and carry
on** syncs anyway. If Blackbaud ever answers with no meetings at all,
calendars are always left alone. To keep within Blackbaud's daily limit,
**Check for changes now** re-reads the next two weeks and uses what was read
before for the rest; the scheduled run re-reads everything.

**How it keeps up.** The `insights-calendars` job runs at 2:15am each night
(or each Monday, if IT chose weekly when setting it up). It reads Blackbaud,
checks every calendar, puts in what changed (a room change, a new student,
someone leaving a class) and puts back classes someone deleted or edited.
**Check for changes now** (only the people whose classes changed) and **Check
every calendar now** start a run straight away.

**Big runs.** Runs happen on the server, not in your browser, so nobody needs
to keep the page open. While one is going, **Where it stands** shows what it's
doing and how many calendars it has updated so far. Whoever started it gets a
notification when it's done (in Insights, and in Slack if they use it), with
how many calendars were updated and anything that went wrong. If a scheduled
run goes wrong, the people named for Class calendars hear. Each person's
calendar is saved as soon as it's done, so a run that stops part way keeps
what it did, and the next run carries on.

**What it never does.** It only changes the events it made (each is marked as
Insights'), never anything else in anyone's calendar. Months before this one
are left as they were, so last month's classes stay in calendars. **Take the
classes out…** removes its events from this month on and switches it off. It
only reads Blackbaud.

IT sets up the job once with `python3 scripts/setup.py calendars`; it uses
the web app's domain-wide delegation with the `calendar.events` scope (the
same one calendar invites use). The setup check says whether the job is
running and how it went.
