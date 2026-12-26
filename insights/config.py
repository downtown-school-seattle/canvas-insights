"""Settings for one school's deployment.

Two sources, both read once at startup:

* Environment variables hold deployment facts and secrets (URLs, client IDs,
  keys). On Cloud Run, secrets come from Secret Manager as env vars.
* TOML (the text in ``SCHOOL_SETTINGS``, or a file at ``SCHOOL_SETTINGS_PATH``)
  holds the school's choices: flag thresholds, which assignment types Canvas can't track,
  how to read a class block from a section. Every value has a default, so the
  file is optional.

Nothing school-specific lives in code.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Instructure-hosted Canvas. Self-hosted Canvas or the beta/test environments
# use different values, so all three can be overridden.
DEFAULT_ISSUER = "https://canvas.instructure.com"
DEFAULT_AUTH_ENDPOINT = "https://sso.canvaslms.com/api/lti/authorize_redirect"
DEFAULT_PLATFORM_JWKS = "https://sso.canvaslms.com/api/lti/security/jwks"


class ConfigError(RuntimeError):
    """A required setting is missing or malformed."""


@dataclass(frozen=True)
class SchoolSettings:
    name: str = "Our school"
    timezone: str = "America/Los_Angeles"
    # Flag a student who has this many missing assignments due within the
    # recent window.
    missing_flag_threshold: int = 3
    recent_window_days: int = 14
    # Submission types Canvas never marks missing on its own.
    untracked_submission_types: tuple[str, ...] = ("on_paper", "none")
    # Optional regex with one capture group, applied to a section's SIS ID and
    # then its name, to label the class block or period (e.g. r"Block ?(\d+)").
    # Empty means "use the section name as is".
    section_label_pattern: str = ""
    # Support flags (each student can carry several).
    low_grade_threshold: float = 70.0  # current grade below this, in percent
    low_summative_threshold: float = 70.0  # summative average below this
    decline_points: float = 10.0  # recent scores this many points below earlier ones
    decline_window: int = 4  # how many scored assignments count as "recent"
    late_threshold: int = 3  # this many late in the recent window
    # Tags: case-insensitive regexes tried on the assignment title, then on
    # its assignment group's name.
    summative_pattern: str = r"\(S\)|summative"
    formative_pattern: str = r"\(F\)|formative"
    # --- Requests: test accommodations and planned absences ---------------
    # What students can ask for on an in-class summative.
    accommodations: tuple[str, ...] = (
        "Time and a Half",
        "Double Time",
        "Lock screen for oral instructions",
        "Lock screen for laptop-writing",
        "Cue Tool",
        "Low distraction setting (nc headphones, dividers, facing away from rest of class, etc.)",
    )
    # Test start times ("HH:MM", 24-hour) and how they're shown.
    test_start_times: tuple[tuple[str, str], ...] = (
        ("08:25", "8:25 AM"),
        ("11:00", "11:00 AM"),
        ("13:00", "1:00 PM"),
    )
    # How long a test runs, in minutes. An accommodation listed in
    # test_blocks changes that: one number is one longer sitting, two
    # numbers are two sittings on the same day.
    test_minutes: int = 70
    test_blocks: tuple[tuple[str, tuple[int, ...]], ...] = (
        ("Time and a Half", (110,)),
        ("Double Time", (70, 70)),
    )
    min_gap_minutes: int = 30  # between the two sittings of a split test
    booking_notice_hours: int = 24
    # Accommodations from Canvas differentiation tags: (tag key, tag label,
    # the accommodation it counts as). Empty: students choose from the whole
    # list above. Otherwise a student is offered only the accommodations
    # their tags give them (see accommodation_tags.py).
    accommodation_tags: tuple[tuple[str, str, str], ...] = ()
    # Shown to students when they choose these accommodations.
    accommodation_notes: tuple[tuple[str, str], ...] = (
        ("Cue Tool", "Cue Tools must be approved by your teacher 24 hours before the test."),
        ("Double Time", "Double time is two sittings of 70 minutes on the same day, at least 30 minutes apart."),
    )
    absence_reasons: tuple[str, ...] = (
        "Family obligation",
        "Religious / spiritual observance",
        "Extracurricular (e.g. sports competition)",
        "College visit",
        "Planned medical",
    )
    # A planned absence lists work due while the student is out and this
    # many days after they return.
    absence_lookahead_days: int = 7
    # Label of the link in Canvas's left-hand menu.
    menu_label: str = "Insights"
    # The school's main color ("#1f4e8c"), used for links, buttons and the
    # edge of every page, printed document and email. Empty keeps Insights'
    # own blue. Must be dark enough to read white text on (4.5:1).
    brand_color: str = ""
    # A second school color (optional): marks today, this week and what's new. Never text.
    accent_color: str = ""
    # Where the logo comes from: "" (none), "upload" (a file uploaded on the
    # Settings page) or "link" (copied from logo_link, a web address).
    logo_source: str = ""
    logo_link: str = ""
    # Delete absences and bookings this many days after they're over
    # (0 keeps them). Run by the nightly job.
    requests_keep_days: int = 0
    # A daily email to teachers with requests waiting on them (needs the
    # nightly job and an email sender; see docs/SETUP.md).
    teacher_reminders: bool = True
    # Canvas messages and calendar invites to students. Off until a school
    # rolls Insights out to students; they still see their own pages.
    student_messages: bool = False
    # A teacher's first ask (an absence to approve, a plan to fill in...):
    # "now" sends a Canvas message right away; "digest" leaves it to the
    # daily summary email.
    first_notice: str = "now"
    # The link to Insights in Canvas's left-hand menu, as copied from the
    # address bar (".../accounts/1/external_tools/123?launch_type=...").
    # Insights usually learns it on its own (see share.py); this overrides.
    canvas_link: str = ""
    # --- Differentiation tags (Student support) ----------------------------
    # Tags are only expected in active courses: ones whose own start and end
    # dates (when a course has them) cover today. A semester course that has
    # ended is then never reported as missing a tag.
    diff_tags_active_only: bool = True
    # Courses that never need tags (advisory, study hall...): a
    # case-insensitive regex tried on the course name and code. Empty: none.
    diff_tags_skip_pattern: str = ""
    # --- Scope & sequence ----------------------------------------------------
    # Departments, in the order they're shown, each with a case-insensitive
    # regex tried on the course code (e.g. ("English", r"^E\d")). Courses
    # that match none land in "Other" until someone assigns them.
    departments: tuple[tuple[str, str], ...] = ()
    # The school year starts in this month (7 = July): "2026-27".
    year_start_month: int = 7
    # --- Features -----------------------------------------------------------
    # Parts of Insights that are switched off (see settings_store.FEATURES).
    # Insights admins switch them on and off on the Settings page.
    features_off: tuple[str, ...] = ()
    # Shown under the start times when students book test accommodations,
    # e.g. "There's no testing during lunch." Empty: nothing.
    test_time_note: str = ""
    # The introduction on the course evaluation form, until reviewers save
    # their own form. Empty: the built-in one.
    evals_intro: str = ""
    # Notes shown with graduation requirements, by requirement id, until
    # the planner's requirements are saved on its setup page.
    planner_notes: tuple[tuple[str, str], ...] = ()
    # Advisors see every student's plan (True), or only their own advisees.
    advisors_see_all: bool = True
    # Academic support (EAP): a score below this (percent) counts as a C- or
    # lower in the Canvas snapshots on a plan.
    eap_low_cutoff: float = 73.0
    # Academic support: teachers of a student on a plan read the whole plan
    # (not the family log or the team's own notes) and add quick notes.
    eap_teachers_see: bool = True
    # AI use disclosures: the form's wording, as JSON (disclosures.py fills
    # in anything not set), and whether students who submitted without one
    # get a reminder the next morning.
    ai_form: str = ""
    ai_reminders: bool = True
    # What's expected (expected.py): teachers' tools and what students see,
    # each off until someone turns it on; the school's instruction words as
    # (word, other forms, meaning); the words that get a second look; and the
    # differentiation tags that mean "clear, explicit directions".
    expected_teachers: bool = False
    expected_students: bool = False
    expected_words: tuple[tuple[str, tuple[str, ...], str], ...] = (
        ("Annotate", ("annotating", "annotations", "annotation", "annotated"),
         "Write short notes as you read, about what you notice or wonder. Usually 1–2 a page, not every line."),
        ("Summarize", ("summarizing", "summary", "summarise"),
         "Say the main idea and the most important points in your own words, in a few sentences. Leave out details and your opinion."),
        ("Analyze", ("analyzing", "analysis", "analyse"),
         "Explain how or why something works, with a piece of evidence for each point. Two or three points is usually enough."),
        ("Brief response", ("short response",), "3–5 sentences. One idea, said clearly."),
        ("Discuss", ("discussion",), "Give more than one side, then say what you think and why."),
        ("Proofread", ("proofreading",), "Read it once, slowly, for spelling, punctuation and missing words. Not a rewrite."),
    )
    expected_checks: tuple[str, ...] = ("everything", "all of it", "every detail", "every page", "every line",
                                        "as much as you can", "as much as possible", "thoroughly", "in depth",
                                        "in detail", "as needed", "be creative")
    expected_tags: tuple[str, ...] = ()
    # Docket (docket/): team tasks for faculty and staff. Off until an
    # Insights admin turns it on.
    docket_on: bool = False
    # Also list Docket in Insights' own menu. Off: once Docket has its own key (a second LTI client ID),
    # it has its own item in Canvas's left-hand menu, and Find, Home and the Add to Docket buttons still
    # reach it. With one key, Insights' menu is the way in, so it's listed whatever this says.
    docket_in_menu: bool = False
    # Pages drawn in the new look (React) where one exists; each person can
    # still choose the classic look for themselves on Your settings.
    new_look: bool = True
    # The school's student information system: "blackbaud" or "veracross".
    # Insights reads years, classes, rosters and students from it (sis.py).
    sis: str = "blackbaud"
    # Dates marked on the year ribbon at the top of every page: breaks,
    # exam weeks and school events, as (name, kind, start, end) with ISO
    # dates and kind "break", "exams" or "event".
    year_marks: tuple[tuple[str, str, str, str], ...] = ()
    # Canvas courses that don't make a student current: one that never ends
    # (a Health or advisory course students stay in after they leave).
    not_current_courses: tuple[int, ...] = ()
    # Global Online Academy: students can plan GOA courses, and GOA credit
    # can be recorded. GOA runs its own Canvas, so its courses aren't read.
    planner_goa: bool = False
    # College counseling: the grades whose students see it in the menu (and
    # keep a college list). A class sent a questionnaire sees it too.
    counseling_grades: tuple[int, ...] = (11, 12)
    # The parts of College counseling in use: questionnaires, lists (college
    # lists, deadlines, results), letters (requests to teachers), notes. A
    # school using Scoir or Naviance may keep only questionnaires.
    counseling_parts: tuple[str, ...] = ("questionnaires", "lists", "letters", "notes")
    # What counselors tell the Insights admins about College counseling.
    counseling_feedback: str = ""

    def blocks_for(self, chosen: list[str] | tuple[str, ...]) -> tuple[int, ...]:
        """Sitting lengths for a test with these accommodations: the longest
        option wins (a split counts by its total)."""
        best: tuple[int, ...] = (self.test_minutes,)
        for name, blocks in self.test_blocks:
            if name in chosen and sum(blocks) > sum(best):
                best = tuple(blocks)
        return best

    @staticmethod
    def _missing(path: str) -> str:
        if path.strip():
            raise ConfigError(f"SCHOOL_SETTINGS_PATH points to a missing file: {path}")
        return ""

    @classmethod
    def from_toml(cls, path: str | os.PathLike | None) -> "SchoolSettings":
        if not path:
            return cls()
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"SCHOOL_SETTINGS_PATH points to a missing file: {p}")
        return cls.from_toml_text(p.read_text())

    @classmethod
    def from_toml_text(cls, text: str, profile: dict | None = None) -> "SchoolSettings":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"School settings are not valid TOML: {e}") from e
        return cls.from_dict(merge(profile or {}, data))

    @classmethod
    def from_dict(cls, data: dict) -> "SchoolSettings":
        school = data.get("school", {})
        flags = data.get("flags", {})
        blind = data.get("blind_spots", {})
        sections = data.get("sections", {})
        tags = data.get("tags", {})
        req = data.get("requests", {})
        cmap = data.get("curriculum", {})
        dtags = data.get("differentiation_tags", {})
        notes = data.get("notifications", {})
        evals = data.get("evals", {})
        planner = data.get("planner", {})
        counsel = data.get("counseling", {})
        features = data.get("features", {})
        d = cls()
        return cls(
            name=school.get("name", d.name),
            timezone=school.get("timezone", d.timezone),
            brand_color=str(school.get("color", d.brand_color)).strip(),
            logo_source="link" if str(school.get("logo_link", "")).strip() else d.logo_source,
            logo_link=str(school.get("logo_link", d.logo_link)).strip(),
            missing_flag_threshold=int(flags.get("missing_threshold", d.missing_flag_threshold)),
            recent_window_days=int(flags.get("recent_window_days", d.recent_window_days)),
            untracked_submission_types=tuple(
                blind.get("untracked_submission_types", d.untracked_submission_types)
            ),
            section_label_pattern=sections.get("label_pattern", d.section_label_pattern),
            low_grade_threshold=float(flags.get("low_grade", d.low_grade_threshold)),
            low_summative_threshold=float(flags.get("low_summative", d.low_summative_threshold)),
            decline_points=float(flags.get("decline_points", d.decline_points)),
            decline_window=int(flags.get("decline_window", d.decline_window)),
            late_threshold=int(flags.get("late_threshold", d.late_threshold)),
            summative_pattern=tags.get("summative_pattern", d.summative_pattern),
            formative_pattern=tags.get("formative_pattern", d.formative_pattern),
            accommodations=tuple(req.get("accommodations", d.accommodations)),
            test_start_times=tuple(
                (str(t["time"]), str(t.get("label") or t["time"])) for t in req["start_times"]
            ) if "start_times" in req else d.test_start_times,
            test_minutes=int(req.get("test_minutes", d.test_minutes)),
            test_blocks=tuple(
                (name, tuple(int(m) for m in mins)) for name, mins in req["test_blocks"].items()
            ) if "test_blocks" in req else d.test_blocks,
            min_gap_minutes=int(req.get("min_gap_minutes", d.min_gap_minutes)),
            booking_notice_hours=int(req.get("booking_notice_hours", d.booking_notice_hours)),
            accommodation_notes=tuple(req["accommodation_notes"].items())
            if "accommodation_notes" in req else d.accommodation_notes,
            absence_reasons=tuple(req.get("absence_reasons", d.absence_reasons)),
            absence_lookahead_days=int(req.get("absence_lookahead_days", d.absence_lookahead_days)),
            menu_label=str(req.get("menu_label", d.menu_label)),
            requests_keep_days=int(req.get("keep_days", d.requests_keep_days)),
            teacher_reminders=bool(notes.get("teacher_summary", req.get("teacher_reminders", d.teacher_reminders))),
            student_messages=bool(notes.get("students", d.student_messages)),
            first_notice="digest" if notes.get("first_notice") == "digest" else d.first_notice,
            departments=tuple((str(k), str(v)) for k, v in cmap["departments"].items())
            if "departments" in cmap else d.departments,
            year_start_month=int(cmap.get("year_start_month", d.year_start_month)),
            diff_tags_active_only=bool(dtags.get("active_courses_only", d.diff_tags_active_only)),
            diff_tags_skip_pattern=str(dtags.get("skip_courses", d.diff_tags_skip_pattern)),
            test_time_note=str(req.get("time_note", d.test_time_note)),
            evals_intro=str(evals.get("intro", d.evals_intro)).strip(),
            counseling_parts=tuple(p for p in ("questionnaires", "lists", "letters", "notes") if p in counsel["parts"])
            if "parts" in counsel else d.counseling_parts,
            counseling_grades=tuple(sorted({int(g) for g in counsel["grades"]})) if "grades" in counsel else d.counseling_grades,
            planner_goa=bool(planner.get("goa", d.planner_goa)),
            planner_notes=tuple((str(k), str(v)) for k, v in (planner.get("requirement_notes") or {}).items()),
            features_off=tuple(str(x) for x in features.get("off", d.features_off)),
        )


def merge(base: dict, over: dict) -> dict:
    """`over` on top of `base`, table by table."""
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


PROFILES = Path(__file__).resolve().parent / "profiles"


def school_profile(canvas_base_url: str, env: dict | None = None) -> dict:
    """A school's own choices (accommodations, the evaluation introduction,
    test times...), underneath SCHOOL_SETTINGS. Either SCHOOL_PROFILE in the
    deployment (TOML text, kept with the school's other deploy settings, not
    in the shared code), or a file named after the Canvas address,
    profiles/<canvas host>.toml, for a school running its own fork.
    SCHOOL_SETTINGS wins over the profile, and the Settings page over both."""
    from urllib.parse import urlparse

    text = ((env or {}).get("SCHOOL_PROFILE") or "").strip()
    if text:
        try:
            return tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"SCHOOL_PROFILE is not valid TOML: {e}") from e

    host = urlparse(canvas_base_url or "").netloc.lower()
    path = PROFILES / f"{host}.toml"
    if not host or "/" in host or not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path.name} is not valid TOML: {e}") from e


@dataclass(frozen=True)
class Settings:
    # Public address of this tool, no trailing slash, e.g.
    # https://insights.example.org
    tool_base_url: str
    # The school's Canvas, e.g. https://example.instructure.com
    canvas_base_url: str
    # LTI developer key client ID (LTI 1.3 launches use no secret). Several
    # can be listed, comma separated, e.g. a key made for a test course and
    # one Canvas created when the app was installed for the whole account.
    lti_client_id: str
    # API developer key, for reading Canvas as the signed-in teacher.
    api_client_id: str
    api_client_secret: str
    # Signs session cookies and encrypts Canvas tokens inside them.
    session_secret: str
    # PEM private key whose public half Canvas reads from /lti/jwks.
    tool_private_key_pem: str
    lti_issuer: str = DEFAULT_ISSUER
    lti_auth_endpoint: str = DEFAULT_AUTH_ENDPOINT
    lti_platform_jwks_url: str = DEFAULT_PLATFORM_JWKS
    # Optional allow-list; empty accepts any deployment of this client ID.
    lti_deployment_ids: tuple[str, ...] = ()
    # Set to the scopes on the API developer key when it enforces scopes.
    api_scopes: tuple[str, ...] = ()
    # Canvas user ids of Insights admins: the only people who choose who can
    # do what on the Settings page, see every request, and run school-wide
    # reads. Empty means every Canvas admin (any admin role, including
    # custom ones such as advisors). Set it.
    insights_admins: tuple[int, ...] = ()
    school: SchoolSettings = field(default_factory=SchoolSettings)
    # Where requests (test accommodations, planned absences) are kept:
    # "firestore" in production; "memory" for tests and local demos only
    # (lost on restart).
    requests_store: str = "memory"
    # Which Firestore database (FIRESTORE_DATABASE): "(default)", or a named
    # one when the project's default database is in Datastore mode.
    firestore_database: str = "(default)"
    # Google Cloud project holding the Firestore database. Empty means the
    # project Insights runs in (read from Cloud Run).
    gcp_project: str = ""
    # Google Calendar for test accommodation invites, and the Google
    # Workspace account Insights acts as to manage it (it must be able to
    # edit that calendar). Leave either empty to skip calendar invites.
    calendar_id: str = ""
    calendar_organizer: str = ""
    # Scope & sequence: read the titles (and sharing, and folder listings) of
    # Google Drive documents linked from Canvas, as the person looking, through
    # domain-wide delegation with the read-only Drive metadata scope
    # (GOOGLE_DRIVE_TITLES=on). Off, links show the words Canvas has for them.
    drive_titles: bool = False
    # The nightly job (python -m insights.jobs): a BigQuery dataset to copy
    # requests into for dashboards (empty skips it), and the Workspace account
    # reminder emails come from (empty uses the calendar organizer).
    bigquery_dataset: str = ""
    reminder_sender: str = ""
    # Course evaluation responses are appended nightly to this table
    # ("dataset.table"), in the columns the school has always used.
    evals_bigquery_table: str = ""
    # Blackbaud (SKY API), optional: the SKY application's ID and secret
    # (developer.blackbaud.com), and the subscription key for the School API.
    # Leave them empty and nothing reads or writes Blackbaud.
    blackbaud_client_id: str = ""
    blackbaud_client_secret: str = ""
    blackbaud_subscription_key: str = ""
    # Docket (docs/DOCKET.md): the Firestore database it keeps to itself, the
    # school's email domains (empty: each person's own), and the Google OAuth
    # client people connect their own Calendar and Drive with (optional).
    docket_database: str = ""
    # A school address (https://insights.school.org) for the links people open outside Canvas: the families'
    # catalog link, calendar links and the logo in emails. It reaches Insights through a proxy that passes on
    # only those public pages (docs/PUBLIC-ADDRESS.md). Empty: those links use TOOL_BASE_URL.
    public_base_url: str = ""
    docket_domains: tuple[str, ...] = ()
    docket_google_client_id: str = ""
    docket_google_client_secret: str = ""

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, secrets: bool = True) -> "Settings":
        """Settings from the environment. ``secrets=False`` is for the nightly
        job, which never signs anyone in: it runs without the session
        secret, the tool's private key or the Canvas API secret."""
        env = dict(os.environ if env is None else env)
        optional = () if secrets else ("SESSION_SECRET", "TOOL_PRIVATE_KEY", "API_CLIENT_SECRET",
                                       "TOOL_BASE_URL", "LTI_CLIENT_ID", "API_CLIENT_ID")
        # The nightly job never reads Blackbaud, so it never gets its secrets.

        def need(name: str) -> str:
            value = env.get(name, "").strip()
            if not value and name not in optional:
                raise ConfigError(f"Missing required setting {name}")
            return value

        def listed(name: str) -> tuple[str, ...]:
            return tuple(s.strip() for s in env.get(name, "").replace("\n", " ").replace(",", " ").split() if s.strip())

        session_secret = need("SESSION_SECRET")
        if secrets and len(session_secret) < 32:
            raise ConfigError("SESSION_SECRET must be at least 32 characters")

        return cls(
            tool_base_url=need("TOOL_BASE_URL").rstrip("/"),
            canvas_base_url=need("CANVAS_BASE_URL").rstrip("/"),
            lti_client_id=need("LTI_CLIENT_ID"),
            api_client_id=need("API_CLIENT_ID"),
            api_client_secret=need("API_CLIENT_SECRET"),
            session_secret=session_secret,
            tool_private_key_pem=need("TOOL_PRIVATE_KEY").replace("\\n", "\n"),
            lti_issuer=env.get("LTI_ISSUER", DEFAULT_ISSUER).rstrip("/"),
            lti_auth_endpoint=env.get("LTI_AUTH_ENDPOINT", DEFAULT_AUTH_ENDPOINT),
            lti_platform_jwks_url=env.get("LTI_PLATFORM_JWKS_URL", DEFAULT_PLATFORM_JWKS),
            lti_deployment_ids=listed("LTI_DEPLOYMENT_IDS"),
            api_scopes=listed("API_SCOPES"),
            insights_admins=tuple(int(x) for x in listed("INSIGHTS_ADMINS") if x.isdigit()),
            requests_store=env.get("REQUESTS_STORE", "firestore").strip() or "firestore",
            firestore_database=env.get("FIRESTORE_DATABASE", "").strip() or "(default)",
            gcp_project=env.get("GCP_PROJECT", env.get("GOOGLE_CLOUD_PROJECT", "")).strip(),
            calendar_id=env.get("ACCOMMODATIONS_CALENDAR_ID", "").strip(),
            calendar_organizer=env.get("CALENDAR_ORGANIZER", "").strip(),
            drive_titles=env.get("GOOGLE_DRIVE_TITLES", "").strip().lower() in ("on", "true", "yes", "1"),
            bigquery_dataset=env.get("BIGQUERY_DATASET", "").strip(),
            reminder_sender=env.get("REMINDER_SENDER", "").strip(),
            evals_bigquery_table=env.get("EVALS_BIGQUERY_TABLE", "").strip(),
            blackbaud_client_id=env.get("BLACKBAUD_CLIENT_ID", "").strip() if secrets else "",
            blackbaud_client_secret=env.get("BLACKBAUD_CLIENT_SECRET", "").strip() if secrets else "",
            blackbaud_subscription_key=env.get("BLACKBAUD_SUBSCRIPTION_KEY", "").strip() if secrets else "",
            docket_database=env.get("DOCKET_DATABASE", "").strip(),
            public_base_url=env.get("PUBLIC_BASE_URL", "").strip().rstrip("/"),
            docket_domains=tuple(d.lower().lstrip("@") for d in listed("DOCKET_DOMAINS")),
            docket_google_client_id=env.get("DOCKET_GOOGLE_CLIENT_ID", "").strip() if secrets else "",
            docket_google_client_secret=env.get("DOCKET_GOOGLE_CLIENT_SECRET", "").strip() if secrets else "",
            # Either a file path, or the TOML itself in SCHOOL_SETTINGS (handy
            # on Cloud Run, where it can be an env var or a secret).
            school=SchoolSettings.from_toml_text(
                env["SCHOOL_SETTINGS"] if env.get("SCHOOL_SETTINGS", "").strip()
                else (Path(env["SCHOOL_SETTINGS_PATH"]).read_text() if env.get("SCHOOL_SETTINGS_PATH", "").strip()
                      and Path(env["SCHOOL_SETTINGS_PATH"]).exists()
                      else SchoolSettings._missing(env.get("SCHOOL_SETTINGS_PATH", ""))),
                profile=school_profile(env.get("CANVAS_BASE_URL", ""), env),
            ),
        )

    @property
    def lti_client_ids(self) -> tuple[str, ...]:
        return tuple(c.strip() for c in self.lti_client_id.replace(",", " ").split() if c.strip())

    @property
    def public_url(self) -> str:
        """Where links opened outside Canvas point: the school's public address, or Insights' own."""
        return self.public_base_url or self.tool_base_url

    @property
    def launch_url(self) -> str:
        return f"{self.tool_base_url}/lti/launch"

    @property
    def login_url(self) -> str:
        return f"{self.tool_base_url}/lti/login"

    @property
    def oauth_redirect_url(self) -> str:
        return f"{self.tool_base_url}/oauth/callback"

    @property
    def blackbaud_redirect_url(self) -> str:
        return f"{self.tool_base_url}/blackbaud/callback"

    @property
    def blackbaud_ready(self) -> bool:
        """All three Blackbaud values are set, so Insights can connect."""
        return bool(self.blackbaud_client_id and self.blackbaud_client_secret and self.blackbaud_subscription_key)
