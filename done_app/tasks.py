"""Taskwarrior-style task & daily quest manager with full gamified settings."""

from __future__ import annotations

import shlex
from datetime import date, datetime, timedelta
from typing import Any

from .db import get_db
from .progression import (
    PRIORITY_TO_TIER,
    TIER_ORDER,
    TIERS,
    award_xp,
    grant_perfect_day_bonus,
)


def parse_due_date(raw: str) -> str | None:
    low = raw.strip().lower()
    today = date.today()
    if low == "today":
        return today.isoformat()
    if low == "tomorrow":
        return (today + timedelta(days=1)).isoformat()
    if low.startswith("+") and low.endswith("d") and low[1:-1].isdigit():
        return (today + timedelta(days=int(low[1:-1]))).isoformat()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_taskwarrior_input(raw_text: str, force_daily: bool = False) -> dict[str, Any]:
    """Parse Taskwarrior-style tokens:
    e.g. 'Solve 5 calculus integrals +study +maths +daily project:study pri:H tier:A due:tomorrow xp:80 gold:40'
    """
    try:
        tokens = shlex.split(raw_text)
    except ValueError:
        tokens = raw_text.split()

    title_parts: list[str] = []
    tags: list[str] = []
    project = ""
    priority: str | None = None
    tier: str | None = None
    due_date: str | None = None
    is_daily = force_daily
    custom_xp: int | None = None
    custom_gold: int | None = None

    for tok in tokens:
        low = tok.lower()
        if tok.startswith("+") and len(tok) > 1:
            tag = tok[1:].lower()
            if tag in ("daily", "everyday", "habit"):
                is_daily = True
            elif tag == "boss":
                tier = "S"
                priority = "H"
                if "boss" not in tags:
                    tags.append("boss")
            elif tag not in tags:
                tags.append(tag)
        elif low.startswith(("project:", "pro:")):
            project = tok.split(":", 1)[1].strip()
        elif low.startswith(("pri:", "priority:")):
            val = tok.split(":", 1)[1].strip().upper()
            if val in ("H", "M", "L"):
                priority = val
        elif low.startswith(("tier:", "diff:", "rank:")):
            val = tok.split(":", 1)[1].strip().upper()
            alias = {"TRIVIAL": "D", "EASY": "C", "NORMAL": "B", "HARD": "A", "BOSS": "S"}
            val = alias.get(val, val)
            if val in TIERS:
                tier = val
        elif low.startswith("due:"):
            parsed = parse_due_date(tok.split(":", 1)[1])
            if parsed:
                due_date = parsed
        elif low.startswith("xp:"):
            val = tok.split(":", 1)[1]
            if val.isdigit():
                custom_xp = int(val)
        elif low.startswith("gold:"):
            val = tok.split(":", 1)[1]
            if val.isdigit():
                custom_gold = int(val)
        else:
            title_parts.append(tok)

    # Resolve tier <-> priority defaults
    if tier is None and priority is not None:
        tier = PRIORITY_TO_TIER[priority]
    elif tier is None:
        tier = "B"
    if priority is None:
        priority = TIERS[tier]["priority"]

    xp_reward = custom_xp if custom_xp is not None else TIERS[tier]["xp"]
    gold_reward = custom_gold if custom_gold is not None else TIERS[tier]["gold"]

    return {
        "title": " ".join(title_parts).strip(),
        "project": project,
        "tags": tags,
        "priority": priority,
        "tier": tier,
        "is_daily": is_daily,
        "due_date": due_date,
        "xp_reward": xp_reward,
        "gold_reward": gold_reward,
    }


def add_task(
    raw_text: str,
    force_daily: bool = False,
    note: str = "",
    source_key: str | None = None,
) -> dict[str, Any]:
    parsed = parse_taskwarrior_input(raw_text, force_daily=force_daily)
    if not parsed["title"]:
        raise ValueError("Task title cannot be empty.")

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO tasks (
            title, project, tags, priority, tier, is_daily,
            xp_reward, gold_reward, due_date, note, source_key, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (
            parsed["title"],
            parsed["project"],
            ",".join(parsed["tags"]),
            parsed["priority"],
            parsed["tier"],
            1 if parsed["is_daily"] else 0,
            parsed["xp_reward"],
            parsed["gold_reward"],
            parsed["due_date"],
            note,
            source_key,
            now_str,
        ),
    )
    task_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(row)


def update_task_settings(
    task_id: int,
    *,
    title: str | None = None,
    project: str | None = None,
    tags: list[str] | str | None = None,
    priority: str | None = None,
    tier: str | None = None,
    is_daily: bool | None = None,
    xp_reward: int | None = None,
    gold_reward: int | None = None,
    due_date: str | None = None,
    note: str | None = None,
    auto_scale_rewards: bool = False,
) -> dict[str, Any] | None:
    """Update any gamified setting on a task."""
    conn = get_db()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        conn.close()
        return None

    updates: dict[str, Any] = {}
    if title is not None and title.strip():
        updates["title"] = title.strip()
    if project is not None:
        updates["project"] = project.strip()
    if tags is not None:
        if isinstance(tags, list):
            updates["tags"] = ",".join(t.strip().lower().lstrip("+") for t in tags if t.strip())
        else:
            updates["tags"] = ",".join(t.strip().lower().lstrip("+") for t in tags.split(",") if t.strip())
    if tier is not None and tier.upper() in TIERS:
        t_up = tier.upper()
        updates["tier"] = t_up
        if priority is None:
            updates["priority"] = TIERS[t_up]["priority"]
        if auto_scale_rewards:
            updates["xp_reward"] = TIERS[t_up]["xp"]
            updates["gold_reward"] = TIERS[t_up]["gold"]
    if priority is not None and priority.upper() in ("L", "M", "H"):
        updates["priority"] = priority.upper()
    if is_daily is not None:
        updates["is_daily"] = 1 if is_daily else 0
    if xp_reward is not None and xp_reward > 0:
        updates["xp_reward"] = int(xp_reward)
    if gold_reward is not None and gold_reward >= 0:
        updates["gold_reward"] = int(gold_reward)
    if due_date is not None:
        updates["due_date"] = parse_due_date(due_date) if due_date.strip() else None
    if note is not None:
        updates["note"] = note.strip()

    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", (*updates.values(), task_id))
        conn.commit()

    updated = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(updated)


def cycle_task_tier(task_id: int, step: int = 1) -> dict[str, Any] | None:
    """Bump a task's Quest Tier up or down (D -> C -> B -> A -> S) and scale its XP/Gold."""
    conn = get_db()
    row = conn.execute("SELECT tier FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    if not row:
        return None
    cur_idx = TIER_ORDER.index(row["tier"]) if row["tier"] in TIER_ORDER else 2
    new_tier = TIER_ORDER[(cur_idx + step) % len(TIER_ORDER)]
    return update_task_settings(task_id, tier=new_tier, auto_scale_rewards=True)


def compute_urgency(task: dict[str, Any]) -> float:
    """Taskwarrior-inspired urgency score for sorting."""
    today = date.today()
    score = 0.0
    tier_weights = {"S": 10.0, "A": 7.0, "B": 4.0, "C": 2.0, "D": 1.0}
    pri_weights = {"H": 5.0, "M": 2.5, "L": 0.5}
    score += tier_weights.get(task["tier"], 4.0)
    score += pri_weights.get(task["priority"], 2.0)

    if task["is_daily"]:
        done_today = task["last_completed_date"] == today.isoformat()
        score += -20.0 if done_today else 6.0
        # Preserve streak urgency
        if not done_today and task["streak"] > 0:
            score += min(task["streak"] * 0.6, 5.0)

    if task["due_date"]:
        try:
            due = date.fromisoformat(task["due_date"])
            delta = (due - today).days
            if delta < 0:
                score += 12.0
            elif delta == 0:
                score += 9.0
            elif delta <= 3:
                score += 6.0
            elif delta <= 7:
                score += 3.0
        except ValueError:
            pass

    if task["project"]:
        score += 1.0
    return round(score, 1)


def list_tasks(
    *,
    include_completed: bool = False,
    daily_only: bool = False,
    oneoff_only: bool = False,
    tag_filter: str | None = None,
    project_filter: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_db()
    query = "SELECT * FROM tasks WHERE status != 'deleted'"
    params: list[Any] = []
    if not include_completed:
        query += " AND (status = 'pending' OR is_daily = 1)"
    if daily_only:
        query += " AND is_daily = 1"
    if oneoff_only:
        query += " AND is_daily = 0"
    if project_filter:
        query += " AND LOWER(project) = ?"
        params.append(project_filter.lower())
    if tag_filter:
        query += " AND (',' || LOWER(tags) || ',') LIKE ?"
        params.append(f"%,{tag_filter.lower().lstrip('+')},%")

    rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    conn.close()

    today_str = date.today().isoformat()
    yesterday_str = (date.today() - timedelta(days=1)).isoformat()
    for r in rows:
        r["done_today"] = bool(r["is_daily"] and r["last_completed_date"] == today_str)
        # Display active streak (0 if broken before yesterday)
        if r["is_daily"] and r["last_completed_date"] not in (today_str, yesterday_str):
            r["active_streak"] = 0
        else:
            r["active_streak"] = r["streak"]
        r["urgency"] = compute_urgency(r)

    rows.sort(key=lambda x: (x["status"] == "completed", x["done_today"], -x["urgency"], x["id"]))
    return rows


def get_task(task_id: int) -> dict[str, Any] | None:
    conn = get_db()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def complete_task(task_id: int) -> dict[str, Any]:
    """Complete a one-off task or check off a daily quest for today, awarding XP, Gold, streaks, and activity log."""
    conn = get_db()
    row = conn.execute("SELECT * FROM tasks WHERE id = ? AND status != 'deleted'", (task_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "message": f"Task #{task_id} not found."}

    today = date.today()
    today_str = today.isoformat()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    is_daily = bool(row["is_daily"])

    if is_daily:
        if row["last_completed_date"] == today_str:
            conn.close()
            return {"ok": False, "message": f"Daily quest #{task_id} '{row['title']}' is already completed today."}
        new_streak = (row["streak"] + 1) if row["last_completed_date"] == yesterday_str else 1
        best_streak = max(row["best_streak"], new_streak)
        conn.execute(
            """
            UPDATE tasks
            SET last_completed_date = ?, streak = ?, best_streak = ?,
                completed_at = ?, completions_count = completions_count + 1
            WHERE id = ?
            """,
            (today_str, new_streak, best_streak, now_str, task_id),
        )
    else:
        if row["status"] == "completed":
            conn.close()
            return {"ok": False, "message": f"Task #{task_id} is already completed."}
        new_streak = 0
        conn.execute(
            """
            UPDATE tasks
            SET status = 'completed', completed_at = ?, completions_count = completions_count + 1
            WHERE id = ?
            """,
            (now_str, task_id),
        )

    tags = [t for t in row["tags"].split(",") if t]
    if row["project"] and row["project"].lower() not in tags:
        tags.append(row["project"].lower())

    conn.execute(
        """
        INSERT INTO task_completions (task_id, completed_at, completed_date, xp_earned, gold_earned)
        VALUES (?, ?, ?, 0, 0)
        """,
        (task_id, now_str, today_str),
    )
    completion_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    xp_info = award_xp(
        base_xp=row["xp_reward"],
        base_gold=row["gold_reward"],
        source="daily" if is_daily else "task",
        description=f"[{row['tier']}] {row['title']}",
        tags=tags,
        priority=row["priority"],
        tier=row["tier"],
        is_daily=is_daily,
        task_streak=new_streak,
        conn=conn,
    )

    conn.execute(
        "UPDATE task_completions SET xp_earned = ?, gold_earned = ? WHERE id = ?",
        (xp_info["earned"], xp_info["gold_earned"], completion_id),
    )

    # Also log to classic done-cli activity logs!
    prefix = f"[Daily #{new_streak}]" if is_daily else f"[Quest {row['tier']}]"
    conn.execute(
        "INSERT INTO logs (timestamp, message) VALUES (?, ?)",
        (now_str, f"{prefix} {row['title']}"),
    )

    perfect_bonus = grant_perfect_day_bonus(conn) if is_daily else None
    conn.commit()
    conn.close()

    return {
        "ok": True,
        "task_id": task_id,
        "title": row["title"],
        "tier": row["tier"],
        "is_daily": is_daily,
        "streak": new_streak,
        "xp": xp_info,
        "perfect_day": perfect_bonus,
    }


def delete_task(task_id: int) -> bool:
    conn = get_db()
    cur = conn.execute("UPDATE tasks SET status = 'deleted' WHERE id = ?", (task_id,))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok
