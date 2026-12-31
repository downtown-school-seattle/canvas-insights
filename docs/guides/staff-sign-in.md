# Sign-in: who is and isn't signing in

**Records → Sign-in** compares Blackbaud with Sign In App each school day.
Insights admins and the people named for Sign-in (Settings → People) can
open it.

- **Today.** Expected students are the ones enrolled in Blackbaud and not
  marked absent there. The page shows how many of them signed in at the
  school's Sign In App site, by grade, and who is expected but hasn't
  signed in. Staff who signed in are counted too. A line shows the
  school's share each school day this year.
- **Not signing in.** Students who aren't signing in regularly, by the
  rules an admin sets: school days missed in a row, or signing in on less
  than a share of recent school days. Days absent in Blackbaud don't count
  either way. Open a student to see every school day: signed in (and when),
  absent, or not signed in. The advisor column comes from Settings →
  Advisees.
- **Least signed in.** Every student this school year, with the fewest
  school days signed in first: days signed in of the days they were
  expected, school days missed in a row, the last day they signed in, and
  their advisor.
- **Staff.** Each member of the Sign In App staff group, and the school
  days they signed in.

**Who hears.** At the time IT sets (9:30 by default), on school days, the
grade-by-grade summary goes to a Slack channel. The people named for
Sign-in get a notification (and a Slack message, if they use Slack) the
day a student starts not signing in regularly, once per stretch. That
student's advisors hear too, with the message set under Setup (switch it
off there). In the evening Insights works the day out again, for late
sign-ins.

**Writing to students and advisors.** On **Not signing in** or **Least
signed in**, tick students and press **Message about…**. Choose their
advisors, the students, or both, and change the wording if you like:
`{first}`, `{name}`, `{grade}` and `{why}` are filled in for each student.
Each person gets their own Canvas message, from you. Students can only be
written to when messages to students are switched on (Settings → Messages
and emails). Insights never writes to students by itself.

**Setup (admins).**
1. In Sign In App, make an API client (Manage → Integrations → API
   clients). Paste its address, key and secret.
2. Choose the site and the students' group (and the staff group, if you
   want staff counted).
3. Under **Absent in Blackbaud**, tick the excuse types that mean absent,
   or use words: "never mean absent" words are checked first, so a tardy
   is never counted as an absence.
4. Set the rules for not signing in regularly, and the Slack channel. Then
   invite Insights' Slack app to that channel.
5. **Read the last 10 school days** builds up history to start with. Each
   read also links students to their Canvas accounts (by the Blackbaud
   ID Canvas keeps, or else their login), so their advisors can be found.

Students are matched to Sign In App by email first, then by a name only one
Sign In App entry has. Insights never guesses between two people. **Students
not matched** lets you match the rest by hand. Breaks marked on the year
ribbon aren't school days.

Each student's sign-in history is kept for the school year, then removed.
IT sets up the job with `python3 scripts/setup.py signin`.
