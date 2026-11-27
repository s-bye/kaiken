"""Config loader (R-024, D-019)."""
import pytest

from app.config import ConfigError, load


def test_defaults_without_a_file(tmp_path):
    s = load(tmp_path / "absent.toml", env={})
    assert s.server.tz_display == "Asia/Bishkek"
    assert s.telegram.notify_default == ["expense", "unparsed"]
    assert s.parser.dedup_window_sec == 300


def test_missing_file_named_explicitly_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="missing"):
        load(env={"TRACKER_CONFIG": str(tmp_path / "absent.toml")})


def test_file_and_env_override(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('[server]\npublic_url = "https://example.test/"\n[telegram]\nallowed_user_ids = [1]\n', encoding="utf-8")
    s = load(f, env={"TRACKER_TELEGRAM_ALLOWED_USER_IDS": "5, 6", "TRACKER_PARSER_DEDUP_WINDOW_SEC": "60"})
    assert s.server.public_url == "https://example.test"
    assert s.telegram.allowed_user_ids == [5, 6]
    assert s.parser.dedup_window_sec == 60


def test_env_list_as_json(tmp_path):
    s = load(tmp_path / "absent.toml", env={"TRACKER_TELEGRAM_NOTIFY_DEFAULT": '["income"]'})
    assert s.telegram.notify_default == ["income"]


def test_legacy_env_names_still_work(tmp_path):
    s = load(tmp_path / "absent.toml", env={"TZ_DISPLAY": "UTC", "DEDUP_WINDOW_SEC": "10"})
    assert (s.server.tz_display, s.parser.dedup_window_sec) == ("UTC", 10)


@pytest.mark.parametrize("toml", ['[telegram]\nbot_token = "x"\n', '[database]\npassword = "x"\n'])
def test_secret_in_the_file_is_an_error(tmp_path, toml):
    f = tmp_path / "config.toml"
    f.write_text(toml, encoding="utf-8")
    with pytest.raises(ConfigError, match="secrets belong in the environment"):
        load(f, env={})


@pytest.mark.parametrize("toml, msg", [
    ('[server]\npublic_url = "ftp://x"\n', "public_url"),
    ('[server]\ntz_display = "Mars/Olympus"\n', "tz_display"),
    ('[telegram]\nnotify_default = ["spam"]\n', "notify_default"),
    ('[telegram]\nunknown_key = 1\n', "unknown_key"),
    ('[server\n', "Expected"),
])
def test_invalid_config_stops_with_a_clear_message(tmp_path, toml, msg):
    f = tmp_path / "config.toml"
    f.write_text(toml, encoding="utf-8")
    with pytest.raises(ConfigError, match=msg):
        load(f, env={})


def test_example_config_is_valid():
    from pathlib import Path
    s = load(Path(__file__).resolve().parents[2] / "config.example.toml", env={})
    assert s.telegram.notify_delay_sec == 30
