"""Metric tracking (--weight, generic metrics), history, statistics, and terminal trend charts."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from .db import get_db
from .progression import award_xp


DEFAULT_UNITS: dict[str, str] = {
    "weight": "kg",
    "bmi": "",
    "body_fat": "%",
    "muscle": "%",
    "water": "L",
    "sleep": "h",
    "steps": "steps",
    "calories": "kcal",
    "study_min": "min",
}


def log_metric(
    name: str,
    value: float,
    *,
    unit: str | None = None,
    note: str = "",
    timestamp: str | None = None,
    source: str = "manual",
    extra: dict[str, Any] | None = None,
    grant_xp: bool = True,
) -> dict[str, Any]:
    metric_name = name.strip().lower()
    metric_unit = unit if unit is not None else DEFAULT_UNITS.get(metric_name, "")
    ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    prev = conn.execute(
        "SELECT value, timestamp FROM metrics WHERE name = ? AND timestamp < ? ORDER BY timestamp DESC LIMIT 1",
        (metric_name, ts),
    ).fetchone()

    cur = conn.execute(
        """
        INSERT INTO metrics (name, value, unit, timestamp, note, source, extra_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (metric_name, float(value), metric_unit, ts, note, source, json.dumps(extra or {})),
    )
    metric_id = cur.lastrowid

    xp_info = None
    if grant_xp:
        xp_info = award_xp(
            base_xp=15,
            base_gold=8,
            source="metric",
            description=f"Logged {metric_name}: {value:g}{(' ' + metric_unit) if metric_unit else ''}",
            tags=["health", metric_name],
            conn=conn,
        )
    else:
        conn.commit()
    conn.close()

    delta = round(float(value) - prev["value"], 2) if prev else None
    return {
        "id": metric_id,
        "name": metric_name,
        "value": float(value),
        "unit": metric_unit,
        "timestamp": ts,
        "delta": delta,
        "previous": prev["value"] if prev else None,
        "xp": xp_info,
    }


def list_metric_names() -> list[dict[str, Any]]:
    conn = get_db()
    rows = conn.execute(
        """
        SELECT name, unit, COUNT(*) as count,
               MAX(timestamp) as last_ts
        FROM metrics
        GROUP BY name
        ORDER BY CASE WHEN name = 'weight' THEN 0 ELSE 1 END, count DESC, name ASC
        """
    ).fetchall()
    result = []
    for r in rows:
        latest = conn.execute(
            "SELECT value FROM metrics WHERE name = ? ORDER BY timestamp DESC, id DESC LIMIT 1",
            (r["name"],),
        ).fetchone()
        result.append(
            {
                "name": r["name"],
                "unit": r["unit"],
                "count": r["count"],
                "latest": latest["value"] if latest else None,
                "last_ts": r["last_ts"],
            }
        )
    conn.close()
    return result


def get_metric_history(name: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Return metric history in chronological order (oldest -> newest) with deltas."""
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM metrics WHERE name = ? ORDER BY timestamp ASC, id ASC",
        (name.strip().lower(),),
    ).fetchall()
    conn.close()

    out: list[dict[str, Any]] = []
    prev_val: float | None = None
    for r in rows:
        d = dict(r)
        try:
            d["extra"] = json.loads(d.get("extra_json") or "{}")
        except json.JSONDecodeError:
            d["extra"] = {}
        d["delta"] = round(d["value"] - prev_val, 2) if prev_val is not None else None
        prev_val = d["value"]
        out.append(d)

    if limit and len(out) > limit:
        out = out[-limit:]
    return out


def get_metric_summary(name: str) -> dict[str, Any]:
    history = get_metric_history(name)
    if not history:
        return {"name": name, "count": 0}

    vals = [h["value"] for h in history]
    latest = history[-1]
    first = history[0]
    unit = latest["unit"]

    # 30-day change
    cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    recent_30 = [h for h in history if h["timestamp"] >= cutoff]
    change_30d = round(latest["value"] - recent_30[0]["value"], 2) if len(recent_30) >= 2 else None

    return {
        "name": name,
        "unit": unit,
        "count": len(history),
        "latest": latest["value"],
        "latest_ts": latest["timestamp"],
        "first": first["value"],
        "first_ts": first["timestamp"],
        "total_change": round(latest["value"] - first["value"], 2),
        "change_30d": change_30d,
        "min": min(vals),
        "max": max(vals),
        "avg": round(sum(vals) / len(vals), 2),
        "latest_extra": latest["extra"],
    }


def render_ascii_chart(
    history: list[dict[str, Any]],
    width: int = 64,
    height: int = 10,
    unit: str = "",
) -> str:
    """Render a clean, high-contrast Unicode line/area trend chart for terminal display."""
    if not history:
        return "No data to plot yet."

    vals = [h["value"] for h in history]
    if len(vals) == 1:
        return f"Single measurement: {vals[0]:.1f} {unit} on {history[0]['timestamp'][:10]}"

    # Resample to `width` buckets if needed
    n = len(vals)
    if n > width:
        sampled = []
        for i in range(width):
            start = int(i * n / width)
            end = max(start + 1, int((i + 1) * n / width))
            bucket = vals[start:end]
            sampled.append(sum(bucket) / len(bucket))
        plot_vals = sampled
    else:
        plot_vals = vals
        width = len(plot_vals)

    v_min = min(plot_vals)
    v_max = max(plot_vals)
    if v_max == v_min:
        v_max = v_min + 1.0

    # Build grid
    grid = [[" " for _ in range(width)] for _ in range(height)]
    prev_row = None
    for x, val in enumerate(plot_vals):
        norm = (val - v_min) / (v_max - v_min)
        row = height - 1 - int(round(norm * (height - 1)))
        row = max(0, min(height - 1, row))
        grid[row][x] = "●"
        # Fill subtle vertical shading below the point
        for r in range(row + 1, height):
            if grid[r][x] == " ":
                grid[r][x] = "·"
        if prev_row is not None and abs(prev_row - row) > 1:
            lo, hi = min(prev_row, row), max(prev_row, row)
            for r in range(lo + 1, hi):
                if grid[r][x] in (" ", "·"):
                    grid[r][x] = "│"
        prev_row = row

    lines: list[str] = []
    for r in range(height):
        if r == 0:
            label = f"{v_max:6.1f}"
        elif r == height // 2:
            label = f"{(v_max + v_min) / 2:6.1f}"
        elif r == height - 1:
            label = f"{v_min:6.1f}"
        else:
            label = "      "
        lines.append(f"{label} ┤{''.join(grid[r])}")

    axis = "       └" + "─" * width
    first_d = history[0]["timestamp"][:10]
    last_d = history[-1]["timestamp"][:10]
    mid_d = history[len(history) // 2]["timestamp"][:10]
    pad_left = max(1, (width - len(first_d) - len(mid_d) - len(last_d)) // 2)
    pad_right = max(1, width - len(first_d) - len(mid_d) - len(last_d) - pad_left)
    date_line = f"        {first_d}{' ' * pad_left}{mid_d}{' ' * pad_right}{last_d}"
    lines.append(axis)
    lines.append(date_line)
    return "\n".join(lines)


def format_metric_history_cli(name: str, limit: int = 30) -> str:
    history = get_metric_history(name)
    if not history:
        return f"No entries found for metric '{name}'."

    summary = get_metric_summary(name)
    unit = f" {summary['unit']}" if summary["unit"] else ""
    sign = "+" if summary["total_change"] > 0 else ""

    lines = [
        f"=== {name.upper()} HISTORY ({summary['count']} entries) ===",
        f"Latest: {summary['latest']:.1f}{unit}  |  Total change: {sign}{summary['total_change']:.1f}{unit}  |  Min: {summary['min']:.1f}{unit}  |  Max: {summary['max']:.1f}{unit}  |  Avg: {summary['avg']:.1f}{unit}",
        "",
        render_ascii_chart(history, width=64, height=10, unit=summary["unit"]),
        "",
    ]

    shown = list(reversed(history[-limit:]))
    lines.append(f"{'Date':<10}  {'Time':<5}  {'Value':>8}  {'Delta':>8}  {'Extra / Note'}")
    lines.append(f"{'-'*10}  {'-'*5}  {'-'*8}  {'-'*8}  {'-'*32}")
    for h in shown:
        d_str = h["timestamp"][:10]
        t_str = h["timestamp"][11:16]
        val_str = f"{h['value']:.1f}{unit}"
        if h["delta"] is None:
            delta_str = "   -"
        else:
            ds = "+" if h["delta"] > 0 else ""
            delta_str = f"{ds}{h['delta']:.1f}"
        extra = h["extra"]
        parts = []
        if "bmi" in extra:
            parts.append(f"BMI {extra['bmi']}")
        if "body_fat_pct" in extra:
            parts.append(f"Fat {extra['body_fat_pct']}%")
        if "muscle_pct" in extra:
            parts.append(f"Muscle {extra['muscle_pct']}%")
        if h["note"]:
            parts.append(h["note"])
        lines.append(f"{d_str:<10}  {t_str:<5}  {val_str:>8}  {delta_str:>8}  {', '.join(parts)}")
    return "\n".join(lines)
