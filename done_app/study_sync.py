"""Study plan reader and optional everyday study quest syncer."""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .db import get_db, load_config
from .progression import TIERS


def get_study_dir() -> Path | None:
    env_dir = os.environ.get("DONE_STUDY_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    cfg_dir = load_config().get("study_dir")
    if cfg_dir:
        return Path(str(cfg_dir)).expanduser()
    return None


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _next_topic_hint(plan_dir: Path, subject_key: str, topics_progress: dict[str, Any]) -> tuple[str, int, int]:
    """Return (next_subtopic_hint, done_items, total_items) for a subject from topics/<subject>.json."""
    tdata = _read_json(plan_dir / "topics" / f"{subject_key}.json")
    if not tdata or "topics" not in tdata:
        return ("", 0, 0)

    total = 0
    done = 0
    next_hint = ""
    subj_prog = topics_progress.get(subject_key, {}) if isinstance(topics_progress, dict) else {}

    for topic in tdata.get("topics", []):
        t_title = topic.get("title", topic.get("id", ""))
        for sub in topic.get("subtopics", []):
            s_title = sub.get("title", sub.get("id", ""))
            for idx, item in enumerate(sub.get("items", [])):
                total += 1
                item_key = f"{topic.get('id','')}/{sub.get('id','')}/{idx}"
                item_file = item.get("file", "")
                is_done = bool(
                    subj_prog.get(item_key)
                    or (item_file and subj_prog.get(item_file))
                    or topics_progress.get(item_file)
                )
                if is_done:
                    done += 1
                elif not next_hint:
                    kind = item.get("kind", "study")
                    next_hint = f"{t_title}: {s_title} ({kind})"
    return (next_hint, done, total)


def _tier_for_weight(weight: int) -> str:
    if weight >= 8:
        return "A"
    if weight >= 4:
        return "B"
    return "C"


def get_study_overview() -> dict[str, Any]:
    """Read configured study plan directory and summarize subjects, mock countdown, weak topics, and progress."""
    study_dir = get_study_dir()
    if study_dir is None:
        return {"found": False, "study_dir": "", "subjects": []}
    plan_dir = study_dir / "_shared" / "plan"
    plan = _read_json(plan_dir / "plan.json")
    if not plan:
        return {"found": False, "study_dir": str(study_dir), "subjects": []}

    state = _read_json(plan_dir / "state.json") or {}
    topics_progress = _read_json(plan_dir / "topics-progress.json") or {}

    mocks = plan.get("mocks", [])
    mock_start = mocks[0] if mocks else None
    days_to_mocks = None
    if mock_start:
        try:
            days_to_mocks = (date.fromisoformat(mock_start) - date.today()).days
        except ValueError:
            pass

    subjects_out: list[dict[str, Any]] = []

    for key, info in plan.get("subjects", {}).items():
        path_data = _read_json(plan_dir / "paths" / f"{key}.json") or {}
        next_hint, done_items, total_items = _next_topic_hint(plan_dir, key, topics_progress)
        stages = path_data.get("stages", [])
        first_stage = stages[0]["name"] if stages else ""
        subjects_out.append(
            {
                "key": key,
                "name": info.get("name", key.title()),
                "folder": info.get("folder", key),
                "weight": info.get("weight", 5),
                "target": info.get("target", ""),
                "goal": path_data.get("goal", info.get("target", "")),
                "stage": first_stage,
                "next_hint": next_hint,
                "done_items": done_items,
                "total_items": total_items,
                "tracked_only": False,
            }
        )

    for key, info in plan.get("tracked", {}).items():
        next_hint, done_items, total_items = _next_topic_hint(plan_dir, key, topics_progress)
        subjects_out.append(
            {
                "key": key,
                "name": info.get("name", key.title()),
                "folder": info.get("folder", key),
                "weight": 3,
                "target": "Daily vocabulary, reading, and speaking practice",
                "goal": f"Daily {info.get('name', key.title())} practice",
                "stage": "Daily Practice",
                "next_hint": next_hint,
                "done_items": done_items,
                "total_items": total_items,
                "tracked_only": True,
            }
        )

    # Weak / due-for-review topics from state.json
    today_str = date.today().isoformat()
    weak_due: list[str] = []
    for tid, tinfo in (state.get("topics") or {}).items():
        if not isinstance(tinfo, dict):
            continue
        rating = tinfo.get("rating", "")
        review_date = tinfo.get("review", "")
        if rating == "weak" or (review_date and review_date <= today_str):
            weak_due.append(tid)

    return {
        "found": True,
        "study_dir": str(study_dir),
        "mock_start": mock_start,
        "mock_end": mocks[1] if len(mocks) > 1 else None,
        "days_to_mocks": days_to_mocks,
        "subjects": subjects_out,
        "weak_due": sorted(weak_due),
    }


def sync_study_quests() -> dict[str, Any]:
    """Automatically create/update everyday study quests from the configured study plan.

    Uses stable `source_key` values so syncing is completely idempotent and preserves
    streaks, completion history, and any custom edits to other tasks.
    """
    overview = get_study_overview()
    if not overview["found"]:
        return {
            "ok": False,
            "message": f"Study plan not found in {overview['study_dir']}/_shared/plan/plan.json",
            "created": 0,
            "updated": 0,
        }

    conn = get_db()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    created = 0
    updated = 0

    days_left = overview["days_to_mocks"]
    mock_start = overview["mock_start"]
    countdown_suffix = f" ({days_left}d to mocks)" if days_left is not None and days_left >= 0 else ""

    def upsert_quest(
        source_key: str,
        title: str,
        tags: list[str],
        tier: str,
        is_daily: bool,
        due_date: str | None,
        note: str,
    ) -> None:
        nonlocal created, updated
        t_cfg = TIERS[tier]
        existing = conn.execute(
            "SELECT id, status FROM tasks WHERE source_key = ?", (source_key,)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE tasks
                SET title = ?, note = ?, due_date = ?,
                    status = CASE WHEN is_daily = 1 AND status = 'deleted' THEN 'pending' ELSE status END
                WHERE id = ?
                """,
                (title, note, due_date, existing["id"]),
            )
            updated += 1
        else:
            conn.execute(
                """
                INSERT INTO tasks (
                    title, project, tags, priority, tier, is_daily,
                    xp_reward, gold_reward, due_date, note, source_key, status, created_at
                )
                VALUES (?, 'study', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    title,
                    ",".join(tags),
                    t_cfg["priority"],
                    tier,
                    1 if is_daily else 0,
                    t_cfg["xp"],
                    t_cfg["gold"],
                    due_date,
                    note,
                    source_key,
                    now_str,
                ),
            )
            created += 1

    # 1. Everyday quest for each subject in plan.json (plus tracked subjects)
    for subj in overview["subjects"]:
        key = subj["key"]
        name = subj["name"]
        tier = _tier_for_weight(subj["weight"])
        hint = subj["next_hint"]
        prog = f"[{subj['done_items']}/{subj['total_items']}]" if subj["total_items"] else ""
        if hint:
            short_hint = hint if len(hint) <= 44 else hint[:41] + "..."
            title = f"{name}: {short_hint}"
        else:
            title = f"{name}: Daily study session"

        note_parts = [f"Goal: {subj['goal']}"]
        if prog:
            note_parts.append(f"Topics progress: {prog}")
        if subj["target"]:
            note_parts.append(f"Target: {subj['target']}")
        upsert_quest(
            source_key=f"study:daily:{key}",
            title=title,
            tags=["study", key],
            tier=tier,
            is_daily=True,
            due_date=None,
            note=" | ".join(note_parts),
        )

    # 2. Spaced Review / Weakness Drill everyday quest from state.json
    weak_due = overview["weak_due"]
    if weak_due:
        preview = ", ".join(weak_due[:5])
        more = f" (+{len(weak_due) - 5} more)" if len(weak_due) > 5 else ""
        upsert_quest(
            source_key="study:daily:review",
            title=f"Spaced Review Drill: {preview}{more}",
            tags=["study", "review"],
            tier="A",
            is_daily=True,
            due_date=None,
            note=f"Weak / due topics from state.json: {', '.join(weak_due)}",
        )

    # 3. Mock Exam Boss Quest (one-off S-tier milestone quest)
    if mock_start:
        upsert_quest(
            source_key="study:boss:mocks",
            title=f"BOSS QUEST: Mock Exams Readiness{countdown_suffix}",
            tags=["study", "boss", "mocks"],
            tier="S",
            is_daily=False,
            due_date=mock_start,
            note=f"Complete revision paths for all 5 exam subjects before {mock_start} ({overview['mock_start']} to {overview['mock_end']}).",
        )

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "created": created,
        "updated": updated,
        "subjects": len(overview["subjects"]),
        "weak_topics": len(weak_due),
        "days_to_mocks": days_left,
    }
