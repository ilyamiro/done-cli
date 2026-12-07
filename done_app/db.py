"""SQLite database layer for done-cli."""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any


def get_data_dir() -> Path:
    db_dir = Path.home() / ".local" / "share" / "done"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir


def load_config() -> dict[str, Any]:
    cfg_path = get_data_dir() / "config.json"
    if not cfg_path.exists():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def get_db_path() -> Path:
    env_path = os.environ.get("DONE_DB_PATH")
    if env_path:
        path = Path(env_path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    return get_data_dir() / "done.db"


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    return conn


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col, col_def in columns.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            message TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            project TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'M',
            tier TEXT NOT NULL DEFAULT 'B',
            is_daily INTEGER NOT NULL DEFAULT 0,
            xp_reward INTEGER NOT NULL DEFAULT 40,
            gold_reward INTEGER NOT NULL DEFAULT 18,
            due_date TEXT,
            note TEXT NOT NULL DEFAULT '',
            source_key TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            completed_at TEXT,
            last_completed_date TEXT,
            streak INTEGER NOT NULL DEFAULT 0,
            best_streak INTEGER NOT NULL DEFAULT 0,
            completions_count INTEGER NOT NULL DEFAULT 0
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_source_key
            ON tasks(source_key) WHERE source_key IS NOT NULL;

        CREATE TABLE IF NOT EXISTS task_completions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            completed_at TEXT NOT NULL,
            completed_date TEXT NOT NULL,
            xp_earned INTEGER NOT NULL,
            gold_earned INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL DEFAULT '',
            timestamp TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'manual',
            extra_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE INDEX IF NOT EXISTS idx_metrics_name_ts
            ON metrics(name, timestamp);

        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            level INTEGER NOT NULL DEFAULT 1,
            xp INTEGER NOT NULL DEFAULT 0,
            total_xp INTEGER NOT NULL DEFAULT 0,
            gold INTEGER NOT NULL DEFAULT 0,
            total_gold INTEGER NOT NULL DEFAULT 0,
            daily_streak INTEGER NOT NULL DEFAULT 0,
            best_daily_streak INTEGER NOT NULL DEFAULT 0,
            streak_shields INTEGER NOT NULL DEFAULT 0,
            perfect_days INTEGER NOT NULL DEFAULT 0,
            last_perfect_date TEXT,
            last_active_date TEXT,
            active_theme TEXT NOT NULL DEFAULT 'obsidian',
            skill_points INTEGER NOT NULL DEFAULT 0,
            xp_elixir_charges INTEGER NOT NULL DEFAULT 0,
            gold_compass_charges INTEGER NOT NULL DEFAULT 0,
            boss_bounty_charges INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS xp_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            xp_delta INTEGER NOT NULL,
            gold_delta INTEGER NOT NULL DEFAULT 0,
            tag TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS unlocked_perks (
            perk_id TEXT PRIMARY KEY,
            rank INTEGER NOT NULL DEFAULT 1,
            unlocked_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS achievements (
            ach_id TEXT PRIMARY KEY,
            unlocked_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS advisor_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            suggested_task TEXT NOT NULL,
            decision TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            task_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS habits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'quit',
            started_at TEXT NOT NULL,
            streak_started_at TEXT NOT NULL,
            best_streak_seconds INTEGER NOT NULL DEFAULT 0,
            streak_days INTEGER NOT NULL DEFAULT 0,
            best_streak_days INTEGER NOT NULL DEFAULT 0,
            last_checkin_date TEXT,
            slips_count INTEGER NOT NULL DEFAULT 0,
            checkins_count INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            archived INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS habit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            habit_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            duration_seconds INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_habit_events_habit_ts
            ON habit_events(habit_id, timestamp);
        """
    )
    # Safe migrations if older dev schema existed
    _ensure_columns(
        conn,
        "tasks",
        {
            "tier": "TEXT NOT NULL DEFAULT 'B'",
            "gold_reward": "INTEGER NOT NULL DEFAULT 18",
            "note": "TEXT NOT NULL DEFAULT ''",
            "source_key": "TEXT",
            "completions_count": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    _ensure_columns(
        conn,
        "task_completions",
        {
            "gold_earned": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    _ensure_columns(
        conn,
        "profile",
        {
            "gold": "INTEGER NOT NULL DEFAULT 0",
            "total_gold": "INTEGER NOT NULL DEFAULT 0",
            "streak_shields": "INTEGER NOT NULL DEFAULT 0",
            "perfect_days": "INTEGER NOT NULL DEFAULT 0",
            "last_perfect_date": "TEXT",
            "xp_elixir_charges": "INTEGER NOT NULL DEFAULT 0",
            "gold_compass_charges": "INTEGER NOT NULL DEFAULT 0",
            "boss_bounty_charges": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    _ensure_columns(
        conn,
        "xp_events",
        {
            "gold_delta": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    conn.execute("INSERT OR IGNORE INTO profile (id) VALUES (1)")
    conn.commit()
