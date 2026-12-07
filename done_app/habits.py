"""Habit tracking for done-cli: 'free from X' (quit) habits and 'building X' (build) habits."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .db import get_db
from .progression import award_xp

QUIT_MILESTONES_DAYS = [1, 3, 7, 14, 30, 60, 90, 180, 365]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return datetime.now()


def format_duration(seconds: int) -> str:
    """Format elapsed seconds into a compact human-readable duration (e.g. '3d 14h' or '4h 12m')."""
    secs = max(0, int(seconds))
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days >= 1:
        return f"{days}d {hours}h"
    if hours >= 1:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def next_milestone_days(elapsed_seconds: int) -> int | None:
    days = elapsed_seconds / 86400.0
    for m in QUIT_MILESTONES_DAYS:
        if days < m:
            return m
    return None


def _resolve_habit(conn, identifier: str | int) -> dict[str, Any] | None:
    """Resolve a habit by numeric ID or case-insensitive name/prefix."""
    ident = str(identifier).strip()
    if not ident:
        return None
    if ident.isdigit():
        row = conn.execute(
            "SELECT * FROM habits WHERE id = ? AND archived = 0", (int(ident),)
        ).fetchone()
        if row:
            return dict(row)
    row = conn.execute(
        "SELECT * FROM habits WHERE LOWER(name) = LOWER(?) AND archived = 0 ORDER BY id ASC LIMIT 1",
        (ident,),
    ).fetchone()
    if row:
        return dict(row)
    row = conn.execute(
        "SELECT * FROM habits WHERE LOWER(name) LIKE LOWER(?) AND archived = 0 ORDER BY id ASC LIMIT 1",
        (f"{ident}%",),
    ).fetchone()
    return dict(row) if row else None


def _enrich_habit(h: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    out = dict(h)
    if h["kind"] == "quit":
        started = _parse_iso(h["streak_started_at"])
        elapsed = max(0, int((now - started).total_seconds()))
        best = max(int(h["best_streak_seconds"]), elapsed)
        out["elapsed_seconds"] = elapsed
        out["elapsed_str"] = format_duration(elapsed)
        out["best_str"] = format_duration(best)
        out["best_streak_seconds_live"] = best
        out["next_milestone_days"] = next_milestone_days(elapsed)
    else:
        today = now.date()
        last = h.get("last_checkin_date")
        active_streak = int(h["streak_days"])
        if last:
            try:
                last_d = date.fromisoformat(last)
                if (today - last_d).days > 1:
                    active_streak = 0
            except ValueError:
                pass
        out["active_streak_days"] = active_streak
        out["done_today"] = last == today.isoformat()
        out["elapsed_str"] = f"{active_streak}d"
        out["best_str"] = f"{int(h['best_streak_days'])}d"
        out["next_milestone_days"] = None
    return out


def add_habit(name: str, kind: str = "quit", note: str = "") -> dict[str, Any]:
    """Create a new 'quit' (free from X) or 'build' (new habit) tracker."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Habit name cannot be empty.")
    kind_clean = "build" if kind.lower() == "build" else "quit"
    now_iso = _now_iso()

    conn = get_db()
    try:
        cur = conn.execute(
            """
            INSERT INTO habits (name, kind, started_at, streak_started_at, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (clean_name, kind_clean, now_iso, now_iso, note.strip()),
        )
        habit_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO habit_events (habit_id, event_type, timestamp, duration_seconds, note)
            VALUES (?, 'start', ?, 0, ?)
            """,
            (habit_id, now_iso, note.strip()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
        return _enrich_habit(dict(row))
    finally:
        conn.close()


def list_habits(kind: str | None = None) -> list[dict[str, Any]]:
    """List all active habits, optionally filtered by 'quit' or 'build'."""
    conn = get_db()
    try:
        if kind in ("quit", "build"):
            rows = conn.execute(
                "SELECT * FROM habits WHERE archived = 0 AND kind = ? ORDER BY id ASC",
                (kind,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM habits WHERE archived = 0 ORDER BY kind DESC, id ASC"
            ).fetchall()
        now = datetime.now()
        return [_enrich_habit(dict(r), now=now) for r in rows]
    finally:
        conn.close()


def log_slip(identifier: str | int, note: str = "") -> dict[str, Any]:
    """Record a slip on a quit habit: saves previous run duration, updates best streak, and restarts clock."""
    conn = get_db()
    try:
        habit = _resolve_habit(conn, identifier)
        if not habit:
            return {"ok": False, "message": f"Habit '{identifier}' not found."}
        if habit["kind"] != "quit":
            return {
                "ok": False,
                "message": f"Habit #{habit['id']} '{habit['name']}' is a build habit. Use --checkin instead.",
            }

        now = datetime.now()
        now_iso = now.isoformat(timespec="seconds")
        prev_started = _parse_iso(habit["streak_started_at"])
        run_seconds = max(0, int((now - prev_started).total_seconds()))
        new_best = max(int(habit["best_streak_seconds"]), run_seconds)
        new_slips = int(habit["slips_count"]) + 1

        conn.execute(
            """
            UPDATE habits
            SET streak_started_at = ?, best_streak_seconds = ?, slips_count = ?
            WHERE id = ?
            """,
            (now_iso, new_best, new_slips, habit["id"]),
        )
        conn.execute(
            """
            INSERT INTO habit_events (habit_id, event_type, timestamp, duration_seconds, note)
            VALUES (?, 'slip', ?, ?, ?)
            """,
            (habit["id"], now_iso, run_seconds, note.strip()),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM habits WHERE id = ?", (habit["id"],)).fetchone()
        return {
            "ok": True,
            "habit": _enrich_habit(dict(updated), now=now),
            "previous_run_seconds": run_seconds,
            "previous_run_str": format_duration(run_seconds),
            "best_str": format_duration(new_best),
            "slips_count": new_slips,
        }
    finally:
        conn.close()


def checkin_habit(identifier: str | int, note: str = "") -> dict[str, Any]:
    """Log a daily check-in for a build habit (or a clean-day check-in for a quit habit) and award XP."""
    conn = get_db()
    try:
        habit = _resolve_habit(conn, identifier)
        if not habit:
            return {"ok": False, "message": f"Habit '{identifier}' not found."}

        now = datetime.now()
        today = now.date()
        today_iso = today.isoformat()
        now_iso = now.isoformat(timespec="seconds")

        if habit.get("last_checkin_date") == today_iso:
            return {
                "ok": False,
                "message": f"Habit #{habit['id']} '{habit['name']}' already checked in today.",
            }

        if habit["kind"] == "build":
            yesterday_iso = (today - timedelta(days=1)).isoformat()
            prev_streak = int(habit["streak_days"])
            new_streak = prev_streak + 1 if habit.get("last_checkin_date") == yesterday_iso else 1
            new_best = max(int(habit["best_streak_days"]), new_streak)
            new_count = int(habit["checkins_count"]) + 1
            conn.execute(
                """
                UPDATE habits
                SET streak_days = ?, best_streak_days = ?, last_checkin_date = ?, checkins_count = ?
                WHERE id = ?
                """,
                (new_streak, new_best, today_iso, new_count, habit["id"]),
            )
            conn.execute(
                """
                INSERT INTO habit_events (habit_id, event_type, timestamp, duration_seconds, note)
                VALUES (?, 'checkin', ?, 0, ?)
                """,
                (habit["id"], now_iso, note.strip()),
            )
            xp = award_xp(
                base_xp=25,
                base_gold=10,
                source="daily",
                description=f"Habit check-in: {habit['name']}",
                tags=["habit"],
                tier="C",
                is_daily=True,
                task_streak=new_streak,
                conn=conn,
            )
        else:
            prev_started = _parse_iso(habit["streak_started_at"])
            elapsed = max(0, int((now - prev_started).total_seconds()))
            new_best = max(int(habit["best_streak_seconds"]), elapsed)
            new_count = int(habit["checkins_count"]) + 1
            conn.execute(
                """
                UPDATE habits
                SET best_streak_seconds = ?, last_checkin_date = ?, checkins_count = ?
                WHERE id = ?
                """,
                (new_best, today_iso, new_count, habit["id"]),
            )
            conn.execute(
                """
                INSERT INTO habit_events (habit_id, event_type, timestamp, duration_seconds, note)
                VALUES (?, 'checkin', ?, ?, ?)
                """,
                (habit["id"], now_iso, elapsed, note.strip()),
            )
            xp = award_xp(
                base_xp=20,
                base_gold=8,
                source="daily",
                description=f"Clean day check-in: {habit['name']}",
                tags=["habit"],
                tier="C",
                is_daily=True,
                task_streak=max(1, elapsed // 86400),
                conn=conn,
            )

        conn.commit()
        updated = conn.execute("SELECT * FROM habits WHERE id = ?", (habit["id"],)).fetchone()
        return {
            "ok": True,
            "habit": _enrich_habit(dict(updated), now=now),
            "xp": xp,
        }
    finally:
        conn.close()


def get_habit_history(identifier: str | int, limit: int = 30) -> dict[str, Any]:
    """Return a habit and its chronological event history (starts, slips, check-ins)."""
    conn = get_db()
    try:
        habit = _resolve_habit(conn, identifier)
        if not habit:
            return {"ok": False, "message": f"Habit '{identifier}' not found."}
        events = conn.execute(
            """
            SELECT * FROM habit_events
            WHERE habit_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (habit["id"], limit),
        ).fetchall()
        return {
            "ok": True,
            "habit": _enrich_habit(habit),
            "events": [dict(e) for e in events],
        }
    finally:
        conn.close()


def delete_habit(identifier: str | int) -> dict[str, Any]:
    """Delete a habit and its event history."""
    conn = get_db()
    try:
        habit = _resolve_habit(conn, identifier)
        if not habit:
            return {"ok": False, "message": f"Habit '{identifier}' not found."}
        conn.execute("DELETE FROM habit_events WHERE habit_id = ?", (habit["id"],))
        conn.execute("DELETE FROM habits WHERE id = ?", (habit["id"],))
        conn.commit()
        return {"ok": True, "id": habit["id"], "name": habit["name"]}
    finally:
        conn.close()


def format_habits_table(habits: list[dict[str, Any]]) -> str:
    if not habits:
        return (
            "No habits tracked yet.\n"
            "  Quit a habit:  done-cli --quit \"Habit name\"\n"
            "  Build a habit: done-cli --build \"Habit name\""
        )
    lines = [
        f"{'ID':>3}  {'Mode':<9}  {'Current':<10}  {'Best':<10}  {'Slips/Chk':<9}  {'Next Goal':<10}  {'Habit'}",
        "-" * 78,
    ]
    for h in habits:
        mode = "FREE FROM" if h["kind"] == "quit" else "BUILD"
        if h["kind"] == "quit":
            counts = f"{h['slips_count']}s/{h['checkins_count']}c"
            nxt = f"{h['next_milestone_days']}d" if h["next_milestone_days"] else "365d+"
        else:
            mark = "✓" if h.get("done_today") else "·"
            counts = f"{h['checkins_count']}c {mark}"
            nxt = "-"
        lines.append(
            f"{h['id']:>3}  {mode:<9}  {h['elapsed_str']:<10}  {h['best_str']:<10}  {counts:<9}  {nxt:<10}  {h['name']}"
        )
    return "\n".join(lines)


def format_habit_history(res: dict[str, Any]) -> str:
    if not res["ok"]:
        return res["message"]
    h = res["habit"]
    label = f"Free from {h['name']}" if h["kind"] == "quit" else f"Building: {h['name']}"
    lines = [
        f"Habit #{h['id']} — {label}",
        f"Current: {h['elapsed_str']}  |  Best: {h['best_str']}  |  Slips: {h['slips_count']}  |  Check-ins: {h['checkins_count']}",
        "-" * 72,
    ]
    events = res["events"]
    if not events:
        lines.append("No events yet.")
        return "\n".join(lines)
    for e in events:
        ts = e["timestamp"].replace("T", " ")[:16]
        ev = e["event_type"].upper()
        extra = ""
        if e["event_type"] == "slip":
            extra = f" (after {format_duration(e['duration_seconds'])})"
        elif e["event_type"] == "checkin" and h["kind"] == "quit":
            extra = f" (at {format_duration(e['duration_seconds'])})"
        note_s = f" — {e['note']}" if e["note"] else ""
        lines.append(f"  {ts}  {ev:<8}{extra}{note_s}")
    return "\n".join(lines)
