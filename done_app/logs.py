"""Activity logging (classic done-cli functionality)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .db import get_db
from .progression import award_xp


def parse_date(date_str: str, end_of_day: bool = False) -> datetime:
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(date_str, fmt)
            if end_of_day:
                return dt.replace(hour=23, minute=59, second=59)
            return dt.replace(hour=0, minute=0, second=0)
        except ValueError:
            pass
    raise ValueError(f"Invalid date format: '{date_str}'. Expected DD.MM.YYYY or YYYY-MM-DD")


def log_action(message: str, grant_xp: bool = True) -> dict[str, Any]:
    conn = get_db()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.execute(
        "INSERT INTO logs (timestamp, message) VALUES (?, ?)", (now_str, message)
    )
    entry_id = cur.lastrowid
    xp_info = None
    if grant_xp:
        xp_info = award_xp(
            base_xp=10,
            source="log",
            description=f"Logged: {message[:60]}",
            conn=conn,
        )
    else:
        conn.commit()
    conn.close()
    return {"id": entry_id, "timestamp": now_str, "message": message, "xp": xp_info}


def delete_entry(entry_id: int) -> bool:
    conn = get_db()
    cur = conn.execute("DELETE FROM logs WHERE id = ?", (entry_id,))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def clear_logs(from_str: str | None = None, until_str: str | None = None, force: bool = False) -> int | None:
    start_dt = parse_date(from_str, end_of_day=False) if from_str else None
    end_dt = parse_date(until_str, end_of_day=True) if until_str else None

    if start_dt and end_dt:
        prompt = f"Are you sure you want to delete logs from {from_str} to {until_str}? [y/N]: "
        query = "DELETE FROM logs WHERE timestamp >= ? AND timestamp <= ?"
        params = (start_dt.strftime("%Y-%m-%d %H:%M:%S"), end_dt.strftime("%Y-%m-%d %H:%M:%S"))
    elif start_dt:
        prompt = f"Are you sure you want to delete logs from {from_str} onwards? [y/N]: "
        query = "DELETE FROM logs WHERE timestamp >= ?"
        params = (start_dt.strftime("%Y-%m-%d %H:%M:%S"),)
    elif end_dt:
        prompt = f"Are you sure you want to delete logs up to {until_str}? [y/N]: "
        query = "DELETE FROM logs WHERE timestamp <= ?"
        params = (end_dt.strftime("%Y-%m-%d %H:%M:%S"),)
    else:
        prompt = "Are you sure you want to delete all activity logs? [y/N]: "
        query = "DELETE FROM logs"
        params = ()

    if not force:
        confirm = input(prompt).strip().lower()
        if confirm not in ("y", "yes"):
            return None

    conn = get_db()
    cur = conn.execute(query, params)
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return deleted


def get_logs(from_str: str | None = None, until_str: str | None = None, days: int | None = 7) -> list[tuple[int, str, str]]:
    now = datetime.now()
    if from_str:
        start_dt = parse_date(from_str, end_of_day=False)
    elif days is not None:
        start_dt = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0)
    else:
        start_dt = datetime(1970, 1, 1)

    if until_str:
        end_dt = parse_date(until_str, end_of_day=True)
    else:
        end_dt = now.replace(hour=23, minute=59, second=59)

    conn = get_db()
    rows = conn.execute(
        "SELECT id, timestamp, message FROM logs WHERE timestamp >= ? AND timestamp <= ? ORDER BY timestamp ASC, id ASC",
        (start_dt.strftime("%Y-%m-%d %H:%M:%S"), end_dt.strftime("%Y-%m-%d %H:%M:%S")),
    ).fetchall()
    conn.close()
    return [(r["id"], r["timestamp"], r["message"]) for r in rows]


def format_stats(rows: list[tuple[int, str, str]]) -> str:
    if not rows:
        return "No logs found for the specified period."

    formatted_rows = []
    for row_id, ts_str, msg in rows:
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        formatted_rows.append(
            {
                "id": str(row_id),
                "date": dt.strftime("%d.%m.%Y"),
                "time": dt.strftime("%H:%M"),
                "message": msg,
                "dt_date": dt.date(),
            }
        )

    id_width = max(len("ID"), max(len(r["id"]) for r in formatted_rows))
    date_width = max(len("Date"), max(len(r["date"]) for r in formatted_rows))
    time_width = max(len("Time"), max(len(r["time"]) for r in formatted_rows))
    msg_width = max(len("Action"), max(len(r["message"]) for r in formatted_rows))

    lines = [
        f"{'ID':<{id_width}}  {'Date':<{date_width}}  {'Time':<{time_width}}  {'Action':<{msg_width}}",
        f"{'-' * id_width}  {'-' * date_width}  {'-' * time_width}  {'-' * msg_width}",
    ]
    last_date = None
    for r in formatted_rows:
        if last_date is not None and r["dt_date"] != last_date:
            lines.append("")
        lines.append(
            f"{r['id']:<{id_width}}  {r['date']:<{date_width}}  {r['time']:<{time_width}}  {r['message']:<{msg_width}}"
        )
        last_date = r["dt_date"]
    return "\n".join(lines)


def format_timeline(rows: list[tuple[int, str, str]]) -> str:
    if not rows:
        return "No logs found for the specified period."

    by_date: dict[Any, list[tuple[int, datetime, str]]] = {}
    for row_id, ts_str, msg in rows:
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        by_date.setdefault(dt.date(), []).append((row_id, dt, msg))

    id_width = max(len(str(r[0])) for r in rows)
    lines: list[str] = []
    first_day = True

    for day_date in sorted(by_date.keys()):
        if not first_day:
            lines.append("")
        first_day = False

        title = f"── {day_date.strftime('%A, %d.%m.%Y')} "
        lines.append(f"{title}{'─' * max(0, 60 - len(title))}")

        entries_by_hour: dict[int, list[tuple[int, datetime, str]]] = {h: [] for h in range(24)}
        for row_id, dt, msg in by_date[day_date]:
            entries_by_hour[dt.hour].append((row_id, dt, msg))

        lines.append("00:00 ──┐")
        for r_id, dt, msg in entries_by_hour[0]:
            lines.append(f"        ├── {dt.strftime('%H:%M')}  [{r_id:>{id_width}}] {msg}")

        for h in range(1, 24):
            lines.append(f"{h:02d}:00 ──┤")
            for r_id, dt, msg in entries_by_hour[h]:
                lines.append(f"        ├── {dt.strftime('%H:%M')}  [{r_id:>{id_width}}] {msg}")

        lines.append("24:00 ──┘")

    return "\n".join(lines)
