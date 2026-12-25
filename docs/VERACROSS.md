# Veracross

Insights can read a school's classes, rosters, students, advisors and staff
from Veracross instead of Blackbaud. Insights only reads from Veracross. It
never writes to it.

**Status: early.** This has been built against Veracross's published API
documentation (API v3) and a test copy of that API. It has not been run
against a real school's Veracross yet. Run the first pilot with someone who
can compare what Insights shows with what Veracross shows.

## What works with Veracross

| Part of Insights | With Veracross |
|---|---|
| Courses & rosters (compare Canvas with the school's classes) | Yes |
| Roster watch (noticing roster changes) | Yes, from changed enrollments |
| Accounts check (who should have Google and Canvas accounts) | Yes, students and current staff |
| Advisors from the school's records | Yes, from each student's advisor |
| Scheduler: fill in teachers and course codes | Yes |
| Class times on Home and calendar links | Not yet (Veracross keeps class times as a rotation, not dated meetings) |
| Academic records, official notes, class attendance flags | Not yet (these read Blackbaud's saved lists) |
| Recording planned absences in attendance | Not yet (it writes to Blackbaud) |

Pages that aren't supported yet say so instead of showing an error.

## What the school's Veracross admin sets up

1. In Veracross, create an **OAuth application** for Insights that uses the
   **Client Credentials** grant.
2. Approve these scopes for it. Insights asks for exactly these:
   - `academics.classes:list`
   - `academics.enrollments:list`
   - `students:list`
   - `staff_faculty:list`
3. Give the client ID and client secret to an Insights admin, by a secure
   route (not plain email).

## What the Insights admin does

1. Go to **Settings → What Insights does → Student records** and choose
   **Veracross**.
2. Enter the **school route**: the short name in your Veracross web address
   (`accounts.veracross.com/<route>/…`). Then enter the client ID, client
   secret and scopes, and select **Connect**. Insights checks them with
   Veracross before saving.
3. Select **Check the connection**. This reads classes, enrollments,
   students and staff once, and shows what it found.
4. Set up **Courses & rosters** as usual. Its terms come from the dates on
   Veracross's classes (below).

## How Insights reads Veracross

- **Sign-in.** Insights asks for an access token with the client ID and
  secret. Tokens last an hour and can't be refreshed. Veracross allows ten
  live tokens per application, so Insights keeps one at a time and asks for
  a new one five minutes before the old one runs out.
- **What's stored.** Insights seals the client ID and secret (encrypted with
  the deployment's session secret) before storing them. It never shows them
  again; Setup shows only their last four characters.
- **Paging.** Every list is read 1,000 rows at a time (the most Veracross
  allows) until a short page comes back.
- **School years.** Insights asks for `school_year` as the year a school year
  starts. For example, it asks for 2026 for 2026-27.
- **Terms.** Veracross classes each carry their own begin and end dates.
  Insights treats each distinct pair of dates as a term. A class that runs
  the whole year is in "Full year". Other terms are named by their dates,
  for example "Aug 25 – Jan 16". Map these to Canvas terms in Setup.
- **Sections.** Insights gives the Canvas sections it makes SIS IDs that
  start with `vc-`. With Blackbaud, they start with `bb-`.
- **Teachers.** Each class's primary teacher is its teacher. Their email
  comes from staff and faculty.
- **Advisors.** Each student's advisor in Veracross. Students with the same
  advisor form an advisory.

## To check in the first pilot

Each of these was decided from the documentation, so check it against the
school's real data:

- Whether `school_year` means the year a school year starts. If it means
  the year it ends, everything will be a year off. This is the first thing
  to check.
- Whether the scope names above match the ones the school's application
  offers.
- How students' `username` and `email_1` compare with Canvas's SIS IDs and
  logins. Insights matches a student by the Veracross person ID first, and
  falls back to `username`.
- Whether classes with more than one teacher need their other teachers.
  Insights reads only the primary teacher for now.
