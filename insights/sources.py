"""Where course data comes from.

``LiveCanvasSource`` reads the Canvas API with the signed-in teacher's token.
A warehouse source (e.g. BigQuery fed by Canvas Data 2) can implement the same
``fetch_course`` method later; the views don't care which one they get.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from .canvas import CanvasClient, CanvasPermissionError


DUE_TIME_FALLBACK = "23:59"
DUE_TIME_KEEP = 6 * 3600


def default_due_time(client: CanvasClient, course_id: int, cache: dict | None = None) -> str:
    """A course's default due time in Canvas ("09:00"), the time a date-only
    due date gets there; the course's own setting, or the account's it
    inherits. Canvas's own default (11:59 PM) if it can't be read. With a
    cache (a dict kept for the app), each course is read at most every few hours."""
    import re
    import time

    key = (client.base_url, course_id)
    if cache is not None:
        hit = cache.get(key)
        if hit and time.time() - hit[1] < DUE_TIME_KEEP:
            return hit[0]
    try:
        raw = str((client.get(f"/courses/{course_id}/settings") or {}).get("default_due_time") or "")
    except Exception:  # noqa: BLE001 - a missing setting never stops a due date
        raw = ""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", raw.strip())
    value = f"{int(m.group(1)):02d}:{m.group(2)}" if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 else DUE_TIME_FALLBACK
    if cache is not None:
        cache[key] = (value, time.time())
    return value


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass
class Assignment:
    id: int
    name: str
    due_at: datetime | None
    points_possible: float | None
    submission_types: tuple[str, ...]
    published: bool
    grading_type: str
    html_url: str = ""
    # Every due date in effect (sections and students can have their own);
    # the top-level due_at is empty when overrides differ.
    all_due_dates: tuple[datetime, ...] = ()
    group_id: int | None = None
    # "S" (summative), "F" (formative) or None; set by the analytics.
    kind: str | None = None
    # Rubric criterion id -> its description, when the assignment has a rubric.
    rubric: dict[str, str] = field(default_factory=dict)
    # False when Canvas leaves it out of the final grade.
    counts: bool = True

    @property
    def has_due_date(self) -> bool:
        return self.due_at is not None or bool(self.all_due_dates)

    @property
    def latest_due(self) -> datetime | None:
        dates = [d for d in (self.due_at, *self.all_due_dates) if d is not None]
        return max(dates) if dates else None


@dataclass
class Submission:
    assignment_id: int
    user_id: int
    workflow_state: str
    submitted_at: datetime | None
    graded_at: datetime | None
    score: float | None
    late: bool
    missing: bool
    late_policy_status: str | None
    excused: bool
    teacher_comment_count: int
    # This student's own due date for the assignment.
    due_at: datetime | None = None
    comments: list[Comment] = field(default_factory=list)
    rubric: list[RubricMark] = field(default_factory=list)
    # Whether the grade is posted (students can see it); None when Canvas
    # didn't say.
    posted: bool | None = None


@dataclass
class Comment:
    author: str
    text: str
    at: datetime | None
    by_student: bool


@dataclass
class RubricMark:
    criterion: str
    points: float | None
    comments: str


@dataclass
class Student:
    id: int
    name: str
    sortable_name: str
    section_ids: tuple[int, ...]
    # The student's current grade in the course as Canvas shows it (percent).
    current_score: float | None = None
    # Ids of the Canvas differentiation tags this student carries.
    diff_tag_ids: tuple[int, ...] = ()


@dataclass
class Section:
    id: int
    name: str
    sis_id: str | None


@dataclass
class AssignmentGroup:
    id: int
    name: str


@dataclass
class DiffTag:
    """A Canvas differentiation tag: a label teachers give students, kept in
    Canvas as a non-collaborative group."""

    id: int
    name: str  # full label, e.g. "Reading support: Level 1"
    short: str = ""  # the tag's own name, e.g. "Level 1"
    set_name: str = ""  # the tag set it belongs to, when that adds anything


@dataclass
class GradingPeriod:
    id: int
    title: str
    start: datetime | None
    end: datetime | None


@dataclass
class CourseData:
    id: int
    name: str
    course_code: str
    sections: list[Section] = field(default_factory=list)
    students: list[Student] = field(default_factory=list)
    assignments: list[Assignment] = field(default_factory=list)
    submissions: list[Submission] = field(default_factory=list)
    groups: list[AssignmentGroup] = field(default_factory=list)
    diff_tags: list[DiffTag] = field(default_factory=list)
    periods: list[GradingPeriod] = field(default_factory=list)
    # Why differentiation tags couldn't be read, if they couldn't.
    diff_tags_note: str = ""


class CourseSource(Protocol):
    def fetch_course(self, course_id: int) -> CourseData: ...


class LiveCanvasSource:
    def __init__(self, client: CanvasClient):
        self.client = client
        # Every differentiation tag in the last course read, including ones
        # nobody has yet, with its tag set and members (for managing tags).
        self.tag_catalog: list[dict] = []

    def fetch_course(self, course_id: int) -> CourseData:
        """One course, read in three lanes at once (who's in it and their tags; its assignments; every submission),
        so it takes as long as the slowest lane rather than all of them one after another."""
        from concurrent.futures import ThreadPoolExecutor

        c = self.client
        with ThreadPoolExecutor(max_workers=3) as lanes:
            people = lanes.submit(self._people, course_id)
            work = lanes.submit(self._work, course_id)
            raw = lanes.submit(lambda: list(c.iter_all(
                f"/courses/{course_id}/students/submissions",
                {"student_ids[]": ["all"], "include[]": ["submission_comments", "rubric_assessment"]},
            )))
            course, sections, by_student, diff_tags = people.result()
            assignments, groups, periods = work.result()
            raw_submissions = raw.result()
        rubric_by_assignment = {a.id: a.rubric for a in assignments}
        submissions = []
        for s in raw_submissions:
            uid = s.get("user_id")
            if uid not in by_student:
                continue  # dropped or inactive student
            comments = s.get("submission_comments") or []
            rubric_names = rubric_by_assignment.get(s["assignment_id"], {})
            submissions.append(
                Submission(
                    assignment_id=s["assignment_id"],
                    user_id=uid,
                    workflow_state=s.get("workflow_state") or "unsubmitted",
                    submitted_at=parse_time(s.get("submitted_at")),
                    graded_at=parse_time(s.get("graded_at")),
                    score=s.get("score"),
                    late=bool(s.get("late")),
                    missing=bool(s.get("missing")),
                    late_policy_status=s.get("late_policy_status"),
                    excused=bool(s.get("excused")),
                    teacher_comment_count=sum(1 for cm in comments if cm.get("author_id") != uid),
                    due_at=parse_time(s.get("cached_due_date")),
                    posted=bool(s["posted_at"]) if "posted_at" in s else None,
                    comments=[
                        Comment(
                            author=cm.get("author_name") or "",
                            text=cm.get("comment") or "",
                            at=parse_time(cm.get("created_at")),
                            by_student=cm.get("author_id") == uid,
                        )
                        for cm in comments
                        if (cm.get("comment") or "").strip()
                    ],
                    rubric=[
                        RubricMark(
                            criterion=rubric_names.get(str(cid), "Criterion"),
                            points=mark.get("points"),
                            comments=mark.get("comments") or "",
                        )
                        for cid, mark in (s.get("rubric_assessment") or {}).items()
                        if isinstance(mark, dict)
                    ],
                )
            )

        return CourseData(
            id=course["id"],
            name=course.get("name") or "",
            course_code=course.get("course_code") or "",
            sections=sections,
            students=sorted(by_student.values(), key=lambda st: st.sortable_name.lower()),
            assignments=assignments,
            submissions=submissions,
            groups=groups,
            diff_tags=diff_tags,
            periods=periods,
            diff_tags_note=self.diff_tags_note,
        )

    def _people(self, course_id: int):
        """The course, its sections, its students (with their current scores) and their differentiation tags."""
        c = self.client
        course = c.get(f"/courses/{course_id}")
        sections = [
            Section(id=s["id"], name=s.get("name") or "", sis_id=s.get("sis_section_id"))
            for s in c.get_all(f"/courses/{course_id}/sections")
        ]
        by_student: dict[int, Student] = {}
        for e in c.get_all(
            f"/courses/{course_id}/enrollments",
            {"type[]": ["StudentEnrollment"], "state[]": ["active"]},
        ):
            u = e.get("user") or {}
            uid = e["user_id"]
            sec = e.get("course_section_id")
            score = (e.get("grades") or {}).get("current_score")
            if uid in by_student:
                st = by_student[uid]
                if sec and sec not in st.section_ids:
                    st.section_ids = (*st.section_ids, sec)
            else:
                by_student[uid] = Student(
                    id=uid,
                    name=u.get("name") or u.get("short_name") or f"Student {uid}",
                    sortable_name=u.get("sortable_name") or u.get("name") or "",
                    section_ids=(sec,) if sec else (),
                    current_score=float(score) if score is not None else None,
                )
        return course, sections, by_student, self._diff_tags(course_id, by_student)

    def _work(self, course_id: int):
        """The course's assignments, assignment groups and grading periods."""
        c = self.client
        assignments = [
            Assignment(
                id=a["id"],
                name=a.get("name") or "",
                due_at=parse_time(a.get("due_at")),
                points_possible=a.get("points_possible"),
                submission_types=tuple(a.get("submission_types") or ()),
                published=bool(a.get("published", True)),
                grading_type=a.get("grading_type") or "points",
                html_url=a.get("html_url") or "",
                all_due_dates=tuple(
                    d for d in (parse_time(x.get("due_at")) for x in a.get("all_dates") or []) if d
                ),
                group_id=a.get("assignment_group_id"),
                rubric={str(r["id"]): r.get("description") or "" for r in a.get("rubric") or [] if "id" in r},
                counts=not a.get("omit_from_final_grade"),
            )
            for a in c.get_all(
                f"/courses/{course_id}/assignments",
                {"order_by": "due_at", "include[]": ["all_dates"]},
            )
        ]
        groups = [
            AssignmentGroup(id=g["id"], name=g.get("name") or "")
            for g in c.get_all(f"/courses/{course_id}/assignment_groups")
        ]
        return assignments, groups, self._grading_periods(course_id)

    def _diff_tags(self, course_id: int, by_student: dict[int, Student]) -> list[DiffTag]:
        """Differentiation tags and who has them.

        Canvas keeps tags as "non-collaborative" groups. Canvas only shows them
        to people allowed to see them; anyone else gets none, and the reason
        is kept in ``self.diff_tags_note`` for the page to show.
        """
        c = self.client
        self.diff_tags_note = ""
        self.tag_catalog = []
        try:
            tag_sets = c.get_all(f"/courses/{course_id}/group_categories", {"collaboration_state": "non_collaborative"})
            # Don't rely on a marker field: a set that also appears in the
            # ordinary (collaborative) list is a group set, not tags. That also
            # covers a Canvas that ignores the filter and returns everything.
            ordinary = {g["id"] for g in c.get_all(f"/courses/{course_id}/group_categories")}
            sets = {
                g["id"]: (g.get("name") or "").strip()
                for g in tag_sets
                if g["id"] not in ordinary and g.get("non_collaborative") is not False
            }
            if not sets:
                return []

            # One paginated call for every tag with its students, if this
            # Canvas allows it; otherwise ask each tag for its students.
            groups = [
                g
                for g in c.get_all(
                    f"/courses/{course_id}/groups",
                    {"collaboration_state": "non_collaborative", "include[]": ["users"]},
                )
                if g.get("group_category_id") in sets
            ]
            seen_sets = {g["group_category_id"] for g in groups}
            for set_id in sets.keys() - seen_sets:
                for g in c.get_all(f"/group_categories/{set_id}/groups"):
                    groups.append({**g, "group_category_id": set_id})
        except CanvasPermissionError as e:
            self.diff_tags_note = f"Canvas didn't share differentiation tags with your account ({e})"
            return []

        per_set: dict[int, int] = {}
        for g in groups:
            per_set[g["group_category_id"]] = per_set.get(g["group_category_id"], 0) + 1

        tags, failed = [], 0
        for g in groups:
            short = (g.get("name") or "").strip()
            set_name = sets.get(g["group_category_id"], "")
            # A tag set ("Reading support" > "Level 1") reads as both names; a
            # single tag is stored with its name on the set and the tag.
            in_set = per_set[g["group_category_id"]] > 1 and set_name and set_name != short
            name = f"{set_name}: {short}" if in_set else short
            users = g.get("users")
            if users is None:
                try:
                    users = c.get_all(f"/groups/{g['id']}/users")
                except CanvasPermissionError:
                    failed += 1
                    continue
            self.tag_catalog.append(
                {
                    "group_id": g["id"],
                    "set_id": g["group_category_id"],
                    "set": set_name,
                    "name": short or set_name or "Tag",
                    "label": name or set_name or "Tag",
                    "members": {u.get("id") for u in users},
                }
            )
            tag = DiffTag(
                id=g["id"],
                name=name or set_name or "Tag",
                short=short or set_name or "Tag",
                set_name=set_name if in_set else "",
            )
            members = 0
            for u in users:
                st = by_student.get(u.get("id"))
                if st and tag.id not in st.diff_tag_ids:
                    st.diff_tag_ids = (*st.diff_tag_ids, tag.id)
                    members += 1
            if members:
                tags.append(tag)
        if failed:
            self.diff_tags_note = f"Canvas didn't share the students in {failed} differentiation tag(s) with your account"
        return sorted(tags, key=lambda t: t.name.lower())

    def _grading_periods(self, course_id: int) -> list[GradingPeriod]:
        """The course's grading periods (quarters, semesters), if it has any."""
        try:
            body = self.client.get(f"/courses/{course_id}/grading_periods", {"per_page": 100})
        except CanvasPermissionError:
            return []
        rows = body.get("grading_periods", []) if isinstance(body, dict) else body
        periods = [
            GradingPeriod(
                id=p["id"],
                title=(p.get("title") or "").strip() or "Grading period",
                start=parse_time(p.get("start_date")),
                end=parse_time(p.get("end_date")),
            )
            for p in rows or []
            if p.get("id") is not None
        ]
        return sorted(periods, key=lambda p: (p.start is None, p.start or datetime.max))

