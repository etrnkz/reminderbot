"""SQLite storage for users, groups, reminders, and admin preferences."""

from contextlib import contextmanager
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "reminder_bot.db")


@contextmanager
def _db(commit: bool = False):
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        if commit:
            conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _db(commit=True) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                started_bot INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT
            );
            CREATE TABLE IF NOT EXISTS active_reminders (
                chat_id INTEGER PRIMARY KEY,
                days INTEGER,
                post_times INTEGER DEFAULT 3,
                custom_message TEXT DEFAULT '',
                last_post_date TEXT,
                started_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS admin_prefs (
                user_id INTEGER PRIMARY KEY,
                target_group_id INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_users_started ON users(started_bot);
        """)
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(active_reminders)").fetchall()
        }
        if "custom_message" not in cols:
            conn.execute("ALTER TABLE active_reminders ADD COLUMN custom_message TEXT DEFAULT ''")


def add_user(user_id, first_name, username) -> None:
    with _db(commit=True) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO users (user_id, first_name, username, started_bot)
               VALUES (?, ?, ?, 1)""",
            (user_id, first_name, username),
        )


def add_group(chat_id, title) -> None:
    with _db(commit=True) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO groups (chat_id, title) VALUES (?, ?)",
            (chat_id, title),
        )


def set_reminder(chat_id, days, post_times=3, custom_message="") -> None:
    with _db(commit=True) as conn:
        conn.execute(
            """INSERT INTO active_reminders
               (chat_id, days, post_times, custom_message, last_post_date)
               VALUES (?, ?, ?, ?, '')
               ON CONFLICT(chat_id) DO UPDATE SET
                   days = excluded.days,
                   post_times = excluded.post_times,
                   custom_message = excluded.custom_message""",
            (chat_id, days, post_times, custom_message),
        )


def update_reminder_days(chat_id, days) -> None:
    with _db(commit=True) as conn:
        conn.execute("UPDATE active_reminders SET days = ? WHERE chat_id = ?", (days, chat_id))


def update_last_post_date(chat_id, date_str) -> None:
    with _db(commit=True) as conn:
        conn.execute(
            "UPDATE active_reminders SET last_post_date = ? WHERE chat_id = ?",
            (date_str, chat_id),
        )


def get_reminder(chat_id):
    with _db() as conn:
        return conn.execute(
            "SELECT * FROM active_reminders WHERE chat_id = ?", (chat_id,)
        ).fetchone()


def get_all_reminders():
    with _db() as conn:
        return conn.execute("SELECT * FROM active_reminders").fetchall()


def remove_reminder(chat_id) -> None:
    with _db(commit=True) as conn:
        conn.execute("DELETE FROM active_reminders WHERE chat_id = ?", (chat_id,))


def get_all_users():
    with _db() as conn:
        return conn.execute("SELECT * FROM users WHERE started_bot = 1").fetchall()


def set_target_group(user_id, group_id) -> None:
    with _db(commit=True) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO admin_prefs (user_id, target_group_id) VALUES (?, ?)",
            (user_id, group_id),
        )


def get_target_group(user_id):
    with _db() as conn:
        row = conn.execute(
            "SELECT target_group_id FROM admin_prefs WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row["target_group_id"] if row else None


def get_user(user_id):
    with _db() as conn:
        return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
