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

    @classmethod
    def from_toml(cls, path: str | os.PathLike | None) -> "SchoolSettings":
        if not path:
            return cls()
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"SCHOOL_SETTINGS_PATH points to a missing file: {p}")
        return cls.from_toml_text(p.read_text())

    @classmethod
    def from_toml_text(cls, text: str) -> "SchoolSettings":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"School settings are not valid TOML: {e}") from e
        school = data.get("school", {})
        flags = data.get("flags", {})
        blind = data.get("blind_spots", {})
        sections = data.get("sections", {})
        tags = data.get("tags", {})
        d = cls()
        return cls(
            name=school.get("name", d.name),
            timezone=school.get("timezone", d.timezone),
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
        )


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
    # Who may open the school-wide student support view: emails or Canvas
    # user IDs, comma separated. Empty means nobody.
    support_team: tuple[str, ...] = ()
    school: SchoolSettings = field(default_factory=SchoolSettings)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = dict(os.environ if env is None else env)

        def need(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                raise ConfigError(f"Missing required setting {name}")
            return value

        def listed(name: str) -> tuple[str, ...]:
            return tuple(s.strip() for s in env.get(name, "").replace("\n", " ").replace(",", " ").split() if s.strip())

        session_secret = need("SESSION_SECRET")
        if len(session_secret) < 32:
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
            support_team=listed("SUPPORT_TEAM"),
            # Either a file path, or the TOML itself in SCHOOL_SETTINGS (handy
            # on Cloud Run, where it can be an env var or a secret).
            school=(
                SchoolSettings.from_toml_text(env["SCHOOL_SETTINGS"])
                if env.get("SCHOOL_SETTINGS", "").strip()
                else SchoolSettings.from_toml(env.get("SCHOOL_SETTINGS_PATH"))
            ),
        )

    @property
    def lti_client_ids(self) -> tuple[str, ...]:
        return tuple(c.strip() for c in self.lti_client_id.replace(",", " ").split() if c.strip())

    @property
    def launch_url(self) -> str:
        return f"{self.tool_base_url}/lti/launch"

    @property
    def login_url(self) -> str:
        return f"{self.tool_base_url}/lti/login"

    @property
    def oauth_redirect_url(self) -> str:
        return f"{self.tool_base_url}/oauth/callback"
