import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

DB_PATH = "bot.db"
TRIAL_DAYS = 5
SUBSCRIPTION_DAYS = 30
FREE_HABIT_LIMIT = 1
FREEZE_COOLDOWN_DAYS = 7
REFERRAL_BONUS_DAYS = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    trial_end TEXT NOT NULL,
    subscribed_until TEXT,
    reminder_time TEXT NOT NULL DEFAULT '09:00',
    last_freeze_at TEXT
);

CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    streak INTEGER NOT NULL DEFAULT 0,
    last_done TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS completions (
    habit_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    frozen INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (habit_id, date),
    FOREIGN KEY (habit_id) REFERENCES habits(id)
);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def user_exists(user_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone() is not None


def get_or_create_user(user_id: int) -> sqlite3.Row:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row:
            return row
        now = datetime.utcnow()
        trial_end = now + timedelta(days=TRIAL_DAYS)
        conn.execute(
            "INSERT INTO users (user_id, created_at, trial_end) VALUES (?, ?, ?)",
            (user_id, now.isoformat(), trial_end.isoformat()),
        )
        return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()


def is_premium(user_row: sqlite3.Row) -> bool:
    now = datetime.utcnow()
    if datetime.fromisoformat(user_row["trial_end"]) > now:
        return True
    if user_row["subscribed_until"] and datetime.fromisoformat(user_row["subscribed_until"]) > now:
        return True
    return False


def extend_subscription(user_id: int, days: int = SUBSCRIPTION_DAYS):
    with get_conn() as conn:
        row = conn.execute("SELECT subscribed_until FROM users WHERE user_id = ?", (user_id,)).fetchone()
        now = datetime.utcnow()
        base = now
        if row and row["subscribed_until"]:
            current_end = datetime.fromisoformat(row["subscribed_until"])
            if current_end > now:
                base = current_end
        new_end = base + timedelta(days=days)
        conn.execute(
            "UPDATE users SET subscribed_until = ? WHERE user_id = ?",
            (new_end.isoformat(), user_id),
        )
        return new_end


def add_trial_bonus_days(user_id: int, days: int = REFERRAL_BONUS_DAYS):
    with get_conn() as conn:
        row = conn.execute("SELECT trial_end FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        now = datetime.utcnow()
        base = max(now, datetime.fromisoformat(row["trial_end"]))
        new_end = base + timedelta(days=days)
        conn.execute("UPDATE users SET trial_end = ? WHERE user_id = ?", (new_end.isoformat(), user_id))
        return new_end


def set_reminder_time(user_id: int, hhmm: str):
    with get_conn() as conn:
        conn.execute("UPDATE users SET reminder_time = ? WHERE user_id = ?", (hhmm, user_id))


def get_habits(user_id: int):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM habits WHERE user_id = ? ORDER BY created_at", (user_id,)
        ).fetchall()


def count_habits(user_id: int) -> int:
    with get_conn() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM habits WHERE user_id = ?", (user_id,)
        ).fetchone()["c"]


def add_habit(user_id: int, name: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO habits (user_id, name, created_at) VALUES (?, ?, ?)",
            (user_id, name, datetime.utcnow().isoformat()),
        )


def remove_habit(user_id: int, habit_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM habits WHERE id = ? AND user_id = ?", (habit_id, user_id)
        )
        conn.execute("DELETE FROM completions WHERE habit_id = ?", (habit_id,))
        return cur.rowcount > 0


def get_habit(habit_id: int, user_id: int):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM habits WHERE id = ? AND user_id = ?", (habit_id, user_id)
        ).fetchone()


def mark_habit_done(habit_id: int, user_id: int):
    """Increments streak once per calendar day; returns (streak, already_done_today)."""
    today = datetime.utcnow().date().isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM habits WHERE id = ? AND user_id = ?", (habit_id, user_id)
        ).fetchone()
        if row is None:
            return None, False
        if row["last_done"] == today:
            return row["streak"], True

        yesterday = (datetime.utcnow().date() - timedelta(days=1)).isoformat()
        new_streak = row["streak"] + 1 if row["last_done"] == yesterday else 1

        conn.execute(
            "UPDATE habits SET streak = ?, last_done = ? WHERE id = ?",
            (new_streak, today, habit_id),
        )
        conn.execute(
            "INSERT OR IGNORE INTO completions (habit_id, date, frozen) VALUES (?, ?, 0)",
            (habit_id, today),
        )
        return new_streak, False


def can_freeze(user_row: sqlite3.Row) -> bool:
    if not user_row["last_freeze_at"]:
        return True
    last = datetime.fromisoformat(user_row["last_freeze_at"])
    return datetime.utcnow() - last >= timedelta(days=FREEZE_COOLDOWN_DAYS)


def freeze_habit(user_id: int, habit_id: int):
    """Returns (status, streak) where status is one of:
    'cooldown', 'not_found', 'already_done', 'ok'."""
    with get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if user is None or not can_freeze(user):
            return "cooldown", None

        habit = conn.execute(
            "SELECT * FROM habits WHERE id = ? AND user_id = ?", (habit_id, user_id)
        ).fetchone()
        if habit is None:
            return "not_found", None

        today = datetime.utcnow().date().isoformat()
        if habit["last_done"] == today:
            return "already_done", habit["streak"]

        conn.execute("UPDATE habits SET last_done = ? WHERE id = ?", (today, habit_id))
        conn.execute(
            "INSERT OR IGNORE INTO completions (habit_id, date, frozen) VALUES (?, ?, 1)",
            (habit_id, today),
        )
        conn.execute(
            "UPDATE users SET last_freeze_at = ? WHERE user_id = ?",
            (datetime.utcnow().isoformat(), user_id),
        )
        return "ok", habit["streak"]


def get_week_calendar(user_id: int):
    """Returns list of {name, streak, cells} where cells is a 7-day list
    (oldest -> today) of 'done' | 'frozen' | 'empty'."""
    today = datetime.utcnow().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]

    with get_conn() as conn:
        habits = conn.execute(
            "SELECT * FROM habits WHERE user_id = ? ORDER BY created_at", (user_id,)
        ).fetchall()

        result = []
        for h in habits:
            placeholders = ",".join("?" * len(days))
            comp_rows = conn.execute(
                f"SELECT date, frozen FROM completions WHERE habit_id = ? AND date IN ({placeholders})",
                (h["id"], *days),
            ).fetchall()
            comp_map = {r["date"]: r["frozen"] for r in comp_rows}

            cells = []
            for d in days:
                if d not in comp_map:
                    cells.append("empty")
                elif comp_map[d]:
                    cells.append("frozen")
                else:
                    cells.append("done")

            result.append({"name": h["name"], "streak": h["streak"], "cells": cells})
        return result


def get_users_by_reminder_time(hhmm: str):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE reminder_time = ?", (hhmm,)
        ).fetchall()


def get_users_with_unfinished_habits():
    """Returns {user_id: [(habit_name, streak), ...]} for habits with streak > 0
    not yet marked done today — used for the streak-risk warning."""
    today = datetime.utcnow().date().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT user_id, name, streak FROM habits "
            "WHERE streak > 0 AND (last_done IS NULL OR last_done != ?)",
            (today,),
        ).fetchall()
        grouped = {}
        for r in rows:
            grouped.setdefault(r["user_id"], []).append((r["name"], r["streak"]))
        return grouped
