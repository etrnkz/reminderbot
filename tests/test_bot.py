"""Unit tests for reminderbot."""

from datetime import date
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import database  # noqa: E402
import main  # noqa: E402
import voice  # noqa: E402


def test_config_parsing():
    assert config._parse_int("abc", 0) == 0
    assert config._parse_int("42", 0) == 42
    assert config._parse_admin_ids("123, --456, bad, 789, 123") == [123, 789]
    assert config.parse_target_date("2027-01-15") == date(2027, 1, 15)
    assert config.parse_target_date("invalid") == date(2026, 6, 2)


def test_generate_post_times():
    assert main.generate_post_times(0) == ("12:00",)
    assert main.generate_post_times(1) == ("12:00",)
    assert main.generate_post_times(3) == ("00:00", "08:00", "16:00")
    assert len(main.generate_post_times(5)) == 5
    assert len(set(main.generate_post_times(13))) == 13
    assert len(main.generate_post_times(50)) == 24


def test_truncate_caption():
    assert main._truncate_caption("short") == "short"
    assert len(main._truncate_caption("a" * 2000)) == main.CAPTION_LIMIT
    assert main._truncate_caption("abcdef", limit=2) == "ab"


def test_build_caption_preserves_message_and_tags():
    mentions = [f'<a href="tg://user?id={i}">User{i}</a>' for i in range(60)]
    cap = main._build_caption("Header", mentions, "Custom note")
    assert "Custom note" in cap
    assert len(cap) <= main.CAPTION_LIMIT
    assert cap.count("<a ") == cap.count("</a>")


def test_get_random_phrase_preserves_pronoun_i(monkeypatch):
    monkeypatch.setattr(voice.random, "choice", lambda seq: "I swear study now!")
    assert voice.get_random_phrase("Alex") == "Alex, I swear study now!"


def test_get_random_phrase_strips_newlines():
    p1 = voice.get_random_phrase()
    assert isinstance(p1, str) and len(p1) > 0
    p2 = voice.get_random_phrase("Alex\nTest")
    assert p2.startswith("Alex Test, ")
    assert "\n" not in p2


def test_database_crud_and_preserve_last_post(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_db()

    database.add_user(1, "Alex", "alex")
    assert database.get_user(1)["username"] == "alex"
    assert len(database.get_all_users()) == 1

    database.add_group(-1001, "Study Group")
    database.set_target_group(1, -1001)
    assert database.get_target_group(1) == -1001

    database.set_reminder(-1001, 5, post_times=3, custom_message="focus")
    database.update_last_post_date(-1001, "2026-05-30")
    database.set_reminder(-1001, 4, post_times=2, custom_message="updated")

    rem = database.get_reminder(-1001)
    assert rem["days"] == 4
    assert rem["post_times"] == 2
    assert rem["custom_message"] == "updated"
    assert rem["last_post_date"] == "2026-05-30"

    database.update_reminder_days(-1001, 3)
    assert database.get_reminder(-1001)["days"] == 3
    assert len(database.get_all_reminders()) == 1
    database.remove_reminder(-1001)
    assert database.get_reminder(-1001) is None
