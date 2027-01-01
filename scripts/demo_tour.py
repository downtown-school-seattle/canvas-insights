"""The demo's people and pages, for the demo start page and the screenshot tour.

Each stop: (route, who, page, what it shows, in the tour?). Routes are the
/demo/... sign-ins in scripts/demo.py; tests check every route here exists.
"""

GROUPS = [
    ("Teachers", [
        ("/demo/home", "Taylor, a teacher", "Home",
         "What's waiting for you: absences to approve, tests to schedule, work recovery and letters to write, "
         "each linking to the page that handles it.", True),
        ("/demo", "Taylor, a teacher", "Course insights",
         "One Canvas course: who may need support and why, grading still to do, missing work and blind spots. "
         "Open a student to see every grade and comment.", True),
        ("/demo/requests", "Taylor, a teacher", "Requests",
         "Planned absences to approve and accommodated tests to book, for your classes or the whole school.", True),
        ("/demo/recovery/teacher", "Taylor, a teacher", "Work recovery",
         "Fill in what a student needs to make up in your class after an absence.", False),
        ("/demo/eap/teacher", "Taylor, a teacher", "Academic support",
         "Give your input on a student's support plan.", False),
        ("/demo/curriculum/teacher", "Sam, a teacher", "Scope & sequence",
         "Write your course's units, summatives and skills, starting from Canvas modules or an earlier year.", False),
        ("/demo/evals/teacher", "Taylor, a teacher", "Course evaluations",
         "Open an evaluation in class, see how many students have answered, and read results once a reviewer "
         "shares them.", True),
        ("/demo/students/teacher", "Taylor, a teacher", "A student",
         "What Insights has about one of your students.", False),
        ("/demo/counseling/teacher", "Taylor, a teacher", "College counseling",
         "Recommendation letter requests from students.", False),
    ]),
    ("Students", [
        ("/demo/home/student", "Devon, a student", "Home",
         "What a teacher, advisor or counselor needs from you, and the parts of Insights you can use.", True),
        ("/demo/student", "Devon, a student", "Requests",
         "Plan an absence ahead of time, or book a time for a test with accommodations.", True),
        ("/demo/recovery/student", "Devon, a student", "Work recovery",
         "Your plan for catching up after an absence.", False),
        ("/demo/planner", "Maya, a student", "4-year plan",
         "Credits earned and in progress from Canvas, the courses planned for the years ahead, and "
         "requirements not yet covered. Students send next year's plan to their advisor.", True),
        ("/demo/planner/jordan", "Jordan, a student", "4-year plan",
         "Another student's plan.", False),
        ("/demo/evals/student", "Devon, a student", "Course evaluations",
         "Answer an evaluation while a teacher has it open in class.", False),
        ("/demo/counseling/student", "Theo, a senior", "College counseling",
         "Questionnaires, college list and letter requests.", False),
        ("/demo/eap/student", "Jordan, a student", "Academic support",
         "Your support plan and check-ins.", False),
    ]),
    ("Advisors, counselors and leaders", [
        ("/demo/support", "An administrator", "Student support",
         "Every student with a support flag across current courses: lowest grade, missing work in the last "
         "14 days, and differentiation tags.", True),
        ("/demo/students", "An administrator", "A student",
         "One student in one place: absences and tests, work recovery, academic support, their 4-year plan "
         "and college counseling.", True),
        ("/demo/recovery", "Jamie, a coordinator", "Work recovery",
         "Every work recovery plan, how far teachers and the student have got, and who it's waiting on.", True),
        ("/demo/eap", "Morgan, a dean", "Academic support",
         "Support plans with their reasons, actions and check-ins. Late and missing work are read from Canvas at "
         "each check-in.", True),
        ("/demo/meetings", "Morgan, a dean", "Support meetings",
         "The student support team's weekly agenda, gathered on its own: attendance lines reached, support check-ins due, "
         "new plans and accommodations, students added by hand. Decisions are kept, and asks go to a teacher's or advisor's Home.", True),
        ("/demo/meetings/advisor", "Riley, an advisor", "Asked by the support meeting",
         "What the support meeting asked of you, to mark done when it is.", False),
        ("/demo/patterns", "Morgan, a dean", "Patterns",
         "Who's changing over the last two weeks, and why; whether academic support, work recovery and support meetings "
         "were followed by better weeks; which courses generate the most support; who has accommodations but doesn't use them.", True),
        ("/demo/accommodations", "Morgan, a dean", "Accommodations",
         "Choose which differentiation tags are accommodations and start a round: each teacher reads their classes' "
         "accommodations and ticks them as read, and you see who has.", True),
        ("/demo/accommodations/teacher", "Taylor, a teacher", "Your students' accommodations",
         "Each class's students and their accommodations, to read at the start of term.", False),
        ("/demo/curriculum", "A curriculum lead", "Scope & sequence",
         "Every course's unit plan by department, with vertical alignment, a timeline of the year's summatives, "
         "connections between courses, progress and shared lists of skills and themes.", True),
        ("/demo/scheduler", "Morgan, a dean", "Scheduler",
         "Next year's master schedule: courses, teachers, rooms and rules, students' requests from 4-year plans "
         "and incoming students, then a schedule built to fit as many requests as possible, ready to export.", True),
        ("/demo/scheduler-adjust", "Morgan, a dean", "Scheduler: adjusting a build",
         "A finished build with a section open beside it: drag sections to another block or students to another section, "
         "and each move is checked (clashes, seats, teachers) as you drag, saved, and can be undone.", True),
        ("/demo/blackbaud", "Avery, an administrator", "Blackbaud",
         "Connecting Blackbaud step by step, then Courses & rosters: Canvas's courses and class lists compared with "
         "Blackbaud, changed only where you tick a change. Recording planned absences in Blackbaud's attendance is off unless an admin turns it on (Setup, step 10).",
         True),
        ("/demo/runbook", "Avery, an administrator", "School-year runbook",
         "The jobs that come round every year, with who owns them and when: on owners' Home as they come due, in their "
         "summary email and on the year ribbon, marked done for this year and carried to the next.", True),
        ("/demo/handover", "Avery, an administrator", "Hand over work",
         "When a colleague leaves or changes roles: everything Insights has them down for (advisees, plans, letters, "
         "asks, duties, Canvas courses), ticked to move to someone else, and undone in one click.", True),
        ("/demo/accounts", "Avery, an administrator", "Accounts check",
         "Blackbaud's people against their Canvas and Google Workspace accounts: who's missing one, whose is suspended, "
         "and accounts still active for people who've left. It only reports.", True),
        ("/demo/admin-tools", "Avery, an administrator", "Admin tools",
         "Where Canvas's admins-only menu item lands: account changes, new students from Ravenna and data retention, "
         "each with where it stands, for the school's Insights admins only.", True),
        ("/demo/lifecycle", "Avery, an administrator", "Account changes",
         "Who joins and leaves, from the school's records: Google accounts made, suspended after the grace days and kept in "
         "the right groups, emails written back to Blackbaud, and lists for door access and the sign-in app. Each kind of "
         "change can be left to the nightly accounts job, with limits.", True),
        ("/demo/advisory", "Avery, an administrator", "Advisory planner",
         "Next year's advisories, grade by grade: drag students between advisors, with each group's size, new students and "
         "support plans, who would change advisor, pairs to keep apart, and the Blackbaud import file at the end.", True),
        ("/demo/admits", "Avery, an administrator", "New students from Ravenna",
         "Admitted students who are coming, compared with Blackbaud, and the Blackbaud import files (candidates, parents, relationships, spouses, roles...) made for the new ones.", True),
        ("/demo/joining", "Avery, an administrator", "A new student's joining checklist",
         "A student from Ravenna, from admission to first day: their checklist ticks In Blackbaud and Google account "
         "itself, and names their last school for the records request.", True),
        ("/demo/summer", "Avery, an administrator", "New school year",
         "August's work in order: Canvas terms, courses and class lists, content, advisories, accounts, dates and course "
         "setup, each with where it stands and a preview before anything changes.", True),
        ("/demo/signatures", "Avery, an administrator", "Email signatures",
         "Everyone's Gmail signature designed once: templates for faculty, staff and students, a campaign banner on its "
         "dates, fields people fill in themselves, and a preview as anyone.", True),
        ("/demo/calendars", "Avery, an administrator", "Class calendars",
         "Everyone's classes from Blackbaud in their own Google Calendar, colour-coded by course, as a series a month: "
         "changed only where Blackbaud changed, checked in full each night, and tried on one person first.", True),
        ("/demo/running", "Morgan, the dean", "Running now",
         "Long work on the server with how far it has got: a schedule build, course copies from Canvas, a Drive "
         "handover that just finished. Whoever started each hears when it's done.", False),
        ("/demo/calendars-running", "Avery, an administrator", "A big calendar run",
         "A run part way through: how many calendars it has updated, on the server, with a notification to whoever "
         "started it when it's done.", False),
        ("/demo/signin", "Avery, an administrator", "Sign-in",
         "Who signed in through Sign In App today, by grade, against who Blackbaud expected; students not signing "
         "in regularly, by the school's rules; staff; and each person's history.", True),
        ("/demo/withdrawn", "Avery, an administrator", "A new student who withdrew",
         "Withdrawn in Ravenna after their joining began: their checklist lists what to undo in Blackbaud, Google and Canvas.", True),
        ("/demo/retention", "Avery, an administrator", "Data retention",
         "The school's retention policy written from its rules, where accounts and Insights' own records stand against it, "
         "and the actions to bring them in line.", True),
        ("/demo/history", "Avery, an administrator", "Changes in Canvas and Blackbaud",
         "Every change Insights made outside itself, in one list: when, who, and from which part (where its undo is).", True),
        ("/demo/onboarding", "Avery, an administrator", "New staff onboarding",
         "A new teacher's checklist in Arrivals & exits: what Insights sees in Canvas, a mentor, and 30/60/90-day check-ins.", True),
        ("/demo/transitions/years", "Avery, an administrator", "Arrivals and exits over the years",
         "Students who joined or left partway through each year, by grade and reason.", True),
        ("/demo/catalog", "Avery, an administrator", "Course catalog",
         "The program of studies from the 4-year planner's course list and Scope & sequence: print it as a PDF or share a link.", True),
        ("/demo/calendar", "Taylor, a teacher", "Test & project calendar",
         "Major work due each school day by class year, the days students have too much, and Try a date before "
         "setting a test's due date.", False),
        ("/demo/ai-disclosure", "Gray, a student", "AI use disclosure",
         "At the bottom of an assignment that asks for one: the school's form, “no AI tools” or a row per tool, signed "
         "by typing a name. A copy goes into SpeedGrader as the student's comment.", False),
        ("/demo/ai-disclosure/teacher", "Taylor, a teacher", "AI use disclosure",
         "At the bottom of an assignment's Edit page: ask for a disclosure, and remind students automatically.", False),
        ("/demo/ai-disclosures", "Taylor, a teacher", "AI use disclosures",
         "In the course's Insights: who filled it in, who submitted without one and who hasn't submitted, what each "
         "wrote, and a reminder to those missing.", False),
        ("/demo/expected", "Gray, a student", "What's expected",
         "Under an assignment: about how long it should take, how much is enough, what done looks like, what the "
         "assignment's instruction words mean here, and a private “how much is enough?” question for the teacher.", False),
        ("/demo/expected/teacher", "Taylor, a teacher", "What's expected",
         "At the bottom of an assignment's Edit page: the card's boxes, a second look at words like “everything”, the "
         "school's meanings, and what's coming up in the course.", False),
        ("/demo/expected/questions", "Taylor, a teacher", "Student questions",
         "What students asked from the card, answered as a Canvas message and, if you like, on the card for the class.", False),
        ("/demo/docket", "Taylor, a teacher", "Docket",
         "Team tasks for faculty and staff: your tasks, and each team's projects as a list, board, calendar, timeline or "
         "dashboard. Kept apart from student records, and never shown to students.", True),
        ("/demo/docket-templates", "Taylor, a teacher", "Docket templates",
         "Work the school does every year, ready to start as a project: safety drills, the Blackbaud rollover, vendors, "
         "devices, the network, accounts, and staff joining or leaving.", False),
        ("/demo/docket-template", "Taylor, a teacher", "Starting a template",
         "Where the project goes, the school year, who holds each role, and every task with its date, before anything is made.", False),
        ("/demo/course-setup", "Avery, an administrator", "Course setup",
         "The school's checklist for getting a course ready: teachers see it as Setup in each course's Insights, "
         "Insights checks what it can in Canvas, and you follow every course and remind teachers.", True),
        ("/demo/rollover", "Avery, an administrator", "Course rollover",
         "Next year's courses with what each has and what it'll start with: a teacher's choice or last year's course, "
         "copied with due dates moved to the new term.", True),
        ("/demo/rollover/teacher", "Taylor, a teacher", "Course rollover",
         "Choose what each of your new courses starts with, and copy your own earlier course straight away.", False),
        ("/demo/attendance", "Avery, an administrator", "Class attendance",
         "Each student's absences and tardies in each class, from a Blackbaud list, with watch and alert lines for each "
         "term or class that flag students to their advisors. Setup chooses the list and the lines.", True),
        ("/demo/attendance/advisor", "Riley, an advisor", "Class attendance",
         "Your advisees' attendance by class, and the ones who reached a line this week.", False),
        ("/demo/planner/advisor", "Riley, an advisor", "4-year plans",
         "Your advisees' plans and the ones waiting for your approval.", False),
        ("/demo/planner/admin", "Avery, an administrator", "4-year plans",
         "Each student's credits and where their plan stands. Filter for plans waiting for approval or seniors "
         "with requirements not covered.", True),
        ("/demo/planner/ahead", "Avery, an administrator", "Looking ahead",
         "Next year's and the year after's sections and teachers, from students' plans, and the graduation "
         "requirements plans don't cover yet.", True),
        ("/demo/evals/reviewer", "A reviewer", "Course evaluations",
         "Courses opened this term, response counts, and results ready to review. Teachers see results only "
         "after a reviewer shares them.", True),
        ("/demo/counseling", "Casey, a counselor", "College counseling",
         "Questionnaires, recommendation letters, deadlines and results for each student in a class year.", True),
        ("/demo/eap/advisor", "Riley, an advisor", "Academic support",
         "Support plans for your advisees.", False),
        ("/demo/students/advisor", "Riley, an advisor", "A student",
         "What an advisor sees about an advisee.", False),
        ("/demo/settings", "Avery, a Canvas admin", "Settings",
         "Turn parts of Insights on or off, run the setup check, and set your school's details.", True),
        ("/demo/usage", "An administrator", "Usage",
         "Which parts people open each week, and whether work recovery and requests are working.", True),
    ]),
]


def stops():
    """Every stop as a dict, in order."""
    for group, items in GROUPS:
        for route, who, page, text, tour in items:
            yield {"group": group, "route": route, "who": who, "page": page, "text": text, "tour": tour,
                   "slug": route.strip("/").replace("/", "-")}
