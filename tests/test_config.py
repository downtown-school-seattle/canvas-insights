import pytest

from insights.config import ConfigError, SchoolSettings, Settings

BASE = {
    "TOOL_BASE_URL": "https://tool.test/",
    "CANVAS_BASE_URL": "https://canvas.test",
    "LTI_CLIENT_ID": "1",
    "API_CLIENT_ID": "2",
    "API_CLIENT_SECRET": "x",
    "SESSION_SECRET": "s" * 40,
    "TOOL_PRIVATE_KEY": "-----BEGIN PRIVATE KEY-----\\nabc\\n-----END PRIVATE KEY-----",
}


def test_from_env_defaults_and_cleanup():
    s = Settings.from_env(BASE)
    assert s.tool_base_url == "https://tool.test"
    assert s.launch_url == "https://tool.test/lti/launch"
    assert "\n" in s.tool_private_key_pem
    assert s.lti_issuer == "https://canvas.instructure.com"
    assert s.school == SchoolSettings()


def test_missing_and_weak_settings_fail_loudly():
    with pytest.raises(ConfigError, match="LTI_CLIENT_ID"):
        Settings.from_env({k: v for k, v in BASE.items() if k != "LTI_CLIENT_ID"})
    with pytest.raises(ConfigError, match="32"):
        Settings.from_env({**BASE, "SESSION_SECRET": "short"})


def test_school_settings_from_env_text_and_lists():
    env = {
        **BASE,
        "LTI_DEPLOYMENT_IDS": "1:a, 2:b",
        "API_SCOPES": "url:GET|/api/v1/courses/:id\nurl:GET|/api/v1/courses/:course_id/sections",
        "SCHOOL_SETTINGS": '[school]\nname = "Demo School"\n[flags]\nmissing_threshold = 4\n[sections]\nlabel_pattern = \'(Block ?\\d+)\'\n',
    }
    s = Settings.from_env(env)
    assert s.lti_deployment_ids == ("1:a", "2:b")
    assert len(s.api_scopes) == 2
    assert s.school.name == "Demo School" and s.school.missing_flag_threshold == 4
    assert s.school.recent_window_days == 14
    assert s.school.section_label_pattern == r"(Block ?\d+)"


def test_bad_toml_is_reported():
    with pytest.raises(ConfigError, match="TOML"):
        Settings.from_env({**BASE, "SCHOOL_SETTINGS": "[flags\n"})


def test_example_file_parses():
    from pathlib import Path

    s = SchoolSettings.from_toml(Path(__file__).parents[1] / "school.example.toml")
    assert s == SchoolSettings()
