"""Unit tests for reminderbot."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import database  # noqa: E402
import voice  # noqa: E402


def test_get_random_phrase_with_and_without_name():
    p1 = voice.get_random_phrase()
    assert isinstance(p1, str) and len(p1) > 0
    p2 = voice.get_random_phrase("Alex")
    assert p2.startswith("Alex, ")


def test_database_crud(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    database.init_db()

    database.add_user(1, "Alex", "alex")
    assert database.get_user(1)["username"] == "alex"
    assert len(database.get_all_users()) == 1

    database.add_group(-1001, "Study Group")
    database.set_target_group(1, -1001)
    assert database.get_target_group(1) == -1001

    database.set_reminder(-1001, 5, post_times=3, custom_message="focus")
    rem = database.get_reminder(-1001)
    assert rem["days"] == 5 and rem["post_times"] == 3 and rem["custom_message"] == "focus"

    database.update_reminder_days(-1001, 4)
    database.update_last_post_date(-1001, "2026-05-30")
    rem = database.get_reminder(-1001)
    assert rem["days"] == 4 and rem["last_post_date"] == "2026-05-30"

    assert len(database.get_all_reminders()) == 1
    database.remove_reminder(-1001)
    assert database.get_reminder(-1001) is None
