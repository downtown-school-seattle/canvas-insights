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
  choose teachers, students or both, anyone to leave out, and the last day
  (June 30 of the school year unless you say otherwise).
- **Events.** **A series each month** makes a class that meets at the same
  time and room through a month one calendar event with its other days added
  (rotating schedules work; there's no weekly pattern needed). That keeps a
  student's year to about a hundred events instead of a thousand, which is
  what makes the first run take minutes rather than hours. **One event per
  meeting** is there if you'd rather. The title is the course (and section,
  if you like) with the block; reminders are off unless you turn on each
  person's own.
- **Colours.** Each course gets one of Google Calendar's eleven colours,
  picked from its name so it stays the same. **Colour rules** come first: a
  course whose name has the text, or whose code starts with it, gets the
  rule's colour (`MATH`, `Science`, `Spanish`). Or choose one colour for
  every class.

**How it keeps up.** The `insights-calendars` job reads Blackbaud every 20
minutes in the school day and changes only the calendars of people whose
classes changed (a room change, a new student, someone leaving a class), so
most runs take seconds and call Google not at all. Each night it checks every
calendar in full and puts back classes someone deleted or edited. **Where it
stands** shows the last run and anyone whose calendar couldn't be changed;
**Check for changes now** and **Check every calendar now** start a run.

**What it never does.** It only changes the events it made (each is marked as
Insights'), never anything else in anyone's calendar. Months before this one
are left as they were, so last month's classes stay in calendars. **Take the
classes out…** removes its events from this month on and switches it off. It
only reads Blackbaud.

IT sets up the job once with `python3 scripts/setup.py calendars`; it uses
the web app's domain-wide delegation with the `calendar.events` scope (the
same one calendar invites use). The setup check says whether the job is
running and how it went.
