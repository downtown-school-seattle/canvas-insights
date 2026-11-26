# Insights for Canvas

A free, MIT-licensed LTI 1.3 tool that gives teachers views of a Canvas course
that Canvas itself doesn't put in one place:

- **Students:** every grade, comment and rubric comment for each student in one
  place, searchable, with a score trend line and SpeedGrader links, and support
  flags: several missing assignments, a low
  grade or summative average, scores dropping, often late, or nothing turned
  in lately. Thresholds are school settings.
- **Grading:** what's waiting to be graded and for how long (one click to
  SpeedGrader), typical
  turnaround from submission to grade, and how much graded work has a comment.
- **Missing work:** missing and late work by student, with a flag for students
  who have several missing assignments recently. Filterable by section.
- **Blind spots:** assignments Canvas can't track: paper or no-submission work
  nobody marks missing, graded work with no due date, and unpublished work
  whose due date has passed.

**Student support** (for account admins, such as a student support team) opens from
Canvas's left-hand menu and shows every student across every current course:
who has flags and in which courses, lowest grade, recent missing work and
differentiation tags, with a page per student showing each course's grade,
flags, missing work and recent comments. It also manages **differentiation
tags across the school**: see where a student has a tag in some courses but
not others, and add or remove tags in all of a student's courses at once,
saved straight to Canvas.

**Requests** (in the same left-hand menu link, for everyone) replaces
request forms for **test accommodations** and **planned absences**. Students
book accommodations for an in-class summative, and the student and teacher
get a Google Calendar invite. Students plan absences against the Canvas work
actually due while they're out, and each class's teacher approves their
part, optionally giving the student new due dates in Canvas.

The **curriculum map** (for teachers and staff) keeps each course's scope and
sequence: units with essential questions, skills, example summatives (read
from Canvas), materials and themes. It shows how skills build across a
department (vertical alignment) and where cross-cutting themes show up, and
builds the course guide, scope and sequence and themes documents an
accreditation self-study asks for. It uses no AI: teachers write and check
everything, and Canvas supplies only summative titles and dates.

A **Settings** page lets Canvas admins, and the people they name for each
area, change day-to-day settings (accommodations, test times, flag
thresholds, departments) without a redeploy. Every change is logged.

Every course view can be narrowed to a Canvas **grading period** (the current one by
default), to one section or one Canvas **differentiation
tag** (tags also show beside each student, sortable and clickable), and to
summative or formative work (from "(S)" and "(F)"
in assignment titles or group names, patterns configurable) or to one
assignment group.

Started at [The Downtown School](https://www.downtownschool.org/) in Seattle and
built so any school can run its own copy.

## How it handles student data

- **It reads Canvas as the signed-in person.** Every request uses their own
  Canvas token, so it can only see what they can already see in Canvas.
- **Analytics are never written down.** A course read from Canvas is kept in
  the server's memory for two minutes, for that teacher only, so changing a
  filter is instant; then it's discarded, and Refresh always reads Canvas
  again. Each person's Canvas token is kept only in their own encrypted
  session cookie.
- **Requests and the curriculum map are the only things stored.** Test
  accommodation bookings and planned absences (what was asked for, the plan,
  and each teacher's decision) are kept in the school's own Firestore
  database so teachers can approve them, along with each person's name and
  school email so calendar invites can reach them. The curriculum map keeps
  teachers' course pages and each course's summative titles and due dates,
  and the Settings page keeps the settings people changed.
  Grades, submissions and comments are never stored.
- **Each school hosts its own copy.** No one, including the authors, ever holds
  another school's data.
- **Students never see analytics.** The Insights course tab only appears for
  teachers, TAs, designers and admins, and launches from other roles are
  refused. Students see only Requests, and only their own.

## Setting it up

About an afternoon for a school's tech lead plus about 15 minutes for a Canvas
admin. See **[docs/SETUP.md](docs/SETUP.md)** for Google Cloud Run; any host
that runs a Python container works.

## School settings

Thresholds, the submission types Canvas can't track, and how to read a class
block from a section name are per-school settings, not code. See
[`school.example.toml`](school.example.toml).

## How it works

```
Canvas ──LTI 1.3 launch──▶ Insights (Flask on Cloud Run) ──▶ teacher's browser
   ▲                              │
   └──── Canvas API, read-only, ──┘
         as the signed-in teacher
```

1. A teacher clicks **Insights** in course navigation. Canvas opens the tool
   inside the course with a signed LTI 1.3 launch, which the tool verifies
   against Canvas's published keys.
2. The first time, Canvas asks the teacher to authorize the tool to read
   Canvas as them (OAuth2). The token is refreshed automatically after that.
3. Each page load reads the course's sections, enrollments, assignments,
   assignment groups and submissions (with comments and rubric assessments)
   from the Canvas API, computes the views, and returns them.

Code map:

| File | What it does |
| --- | --- |
| `insights/lti.py` | LTI 1.3 login and launch, the tool's public key, Canvas configuration JSON |
| `insights/oauth.py` | Canvas OAuth2 sign-in and token refresh |
| `insights/canvas.py` | Canvas API client: pagination and throttling |
| `insights/sources.py` | Reads a course from Canvas into plain objects |
| `insights/analytics.py` | The views, tags and support flags, as pure functions |
| `insights/api.py` | The JSON endpoint behind the page |
| `insights/static/` | The teacher page (no build step, no outside scripts) |

## Development

```
pip install -r requirements.txt pytest
python -m pytest                # tests run against a fake Canvas
python scripts/demo.py          # then open http://localhost:8000/demo
```

The demo signs you in as a teacher of an invented course, so you can try the
pages without a Canvas instance.

## Roadmap

- Advisor view (students grouped by advisor)
- Optional warehouse mode, reading from a school's own data warehouse (for
  example BigQuery fed by Canvas Data 2) instead of the live API
- LTI platform storage, for browsers that block all cookies inside Canvas

## License

MIT. See [LICENSE](LICENSE).
