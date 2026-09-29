import os
import sys
import sqlite3
import argparse
from datetime import datetime, timedelta
from pathlib import Path

def get_db():
    db_dir = Path.home() / ".local" / "share" / "done"
    db_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_dir / "done.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            message TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn

def parse_date(date_str, end_of_day=False):
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(date_str, fmt)
            if end_of_day:
                return dt.replace(hour=23, minute=59, second=59)
            return dt.replace(hour=0, minute=0, second=0)
        except ValueError:
            pass
    raise ValueError(f"Invalid date format: '{date_str}'. Expected format DD.MM.YYYY")

def log_action(message):
    conn = get_db()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("INSERT INTO logs (timestamp, message) VALUES (?, ?)", (now_str, message))
    conn.commit()
    conn.close()

def delete_entry(entry_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM logs WHERE id = ?", (entry_id,))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    if deleted > 0:
        print(f"Deleted entry {entry_id}.")
    else:
        print(f"No entry found with ID {entry_id}.")

def clear_logs(from_str=None, until_str=None):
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
        prompt = "Are you sure you want to delete all data? [y/N]: "
        query = "DELETE FROM logs"
        params = ()

    confirm = input(prompt).strip().lower()
    if confirm not in ("y", "yes"):
        print("Operation cancelled.")
        return

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(query, params)
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    print(f"Deleted {deleted} entries.")

def get_logs(from_str=None, until_str=None):
    now = datetime.now()

    if from_str:
        start_dt = parse_date(from_str, end_of_day=False)
    else:
        start_dt = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0)

    if until_str:
        end_dt = parse_date(until_str, end_of_day=True)
    else:
        end_dt = now.replace(hour=23, minute=59, second=59)

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, timestamp, message FROM logs WHERE timestamp >= ? AND timestamp <= ? ORDER BY timestamp ASC, id ASC",
        (start_dt.strftime("%Y-%m-%d %H:%M:%S"), end_dt.strftime("%Y-%m-%d %H:%M:%S"))
    )
    rows = cursor.fetchall()
    conn.close()
    return rows

def show_stats(from_str=None, until_str=None):
    rows = get_logs(from_str, until_str)

    if not rows:
        print("No logs found for the specified period.")
        return

    formatted_rows = []
    for row in rows:
        row_id, ts_str, msg = row
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        date_formatted = dt.strftime("%d.%m.%Y")
        time_formatted = dt.strftime("%H:%M")
        formatted_rows.append({
            "id": str(row_id),
            "date": date_formatted,
            "time": time_formatted,
            "message": msg,
            "dt_date": dt.date()
        })

    id_width = max(len("ID"), max(len(r["id"]) for r in formatted_rows))
    date_width = max(len("Date"), max(len(r["date"]) for r in formatted_rows))
    time_width = max(len("Time"), max(len(r["time"]) for r in formatted_rows))
    msg_width = max(len("Action"), max(len(r["message"]) for r in formatted_rows))

    header = f"{'ID':<{id_width}}  {'Date':<{date_width}}  {'Time':<{time_width}}  {'Action':<{msg_width}}"
    separator = f"{'-' * id_width}  {'-' * date_width}  {'-' * time_width}  {'-' * msg_width}"

    print(header)
    print(separator)

    last_date = None
    for r in formatted_rows:
        if last_date is not None and r["dt_date"] != last_date:
            print()
        print(f"{r['id']:<{id_width}}  {r['date']:<{date_width}}  {r['time']:<{time_width}}  {r['message']:<{msg_width}}")
        last_date = r["dt_date"]

def show_timeline(from_str=None, until_str=None):
    rows = get_logs(from_str, until_str)

    if not rows:
        print("No logs found for the specified period.")
        return

    by_date = {}
    for row in rows:
        row_id, ts_str, msg = row
        dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        day_date = dt.date()
        if day_date not in by_date:
            by_date[day_date] = []
        by_date[day_date].append((row_id, dt, msg))

    id_width = max(len(str(r[0])) for r in rows)
    first_day = True

    for day_date in sorted(by_date.keys()):
        if not first_day:
            print()
        first_day = False

        title = f"── {day_date.strftime('%A, %d.%m.%Y')} "
        header = f"{title}{'─' * max(0, 60 - len(title))}"
        print(header)

        day_entries = by_date[day_date]
        entries_by_hour = {h: [] for h in range(24)}
        for entry in day_entries:
            row_id, dt, msg = entry
            entries_by_hour[dt.hour].append((row_id, dt, msg))

        print("00:00 ──┐")
        for r_id, dt, msg in entries_by_hour[0]:
            t_str = dt.strftime("%H:%M")
            print(f"        ├── {t_str}  [{r_id:>{id_width}}] {msg}")

        for h in range(1, 24):
            print(f"{h:02d}:00 ──┤")
            for r_id, dt, msg in entries_by_hour[h]:
                t_str = dt.strftime("%H:%M")
                print(f"        ├── {t_str}  [{r_id:>{id_width}}] {msg}")

        print("24:00 ──┘")

def main():
    parser = argparse.ArgumentParser(prog="done", description="Simple activity logger.")
    parser.add_argument("--delete", dest="delete_id", type=int, metavar="ID")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--timeline", action="store_true")
    parser.add_argument("--from", dest="from_date", type=str)
    parser.add_argument("--until", dest="until_date", type=str)
    parser.add_argument("message", nargs="*", type=str)

    args = parser.parse_args()

    if args.delete_id is not None:
        delete_entry(args.delete_id)
    elif args.clear:
        clear_logs(args.from_date, args.until_date)
    elif args.timeline:
        show_timeline(args.from_date, args.until_date)
    elif args.stats or args.from_date or args.until_date:
        show_stats(args.from_date, args.until_date)
    elif args.message:
        msg = " ".join(args.message)
        log_action(msg)
        print(f"Logged: {msg}")
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
