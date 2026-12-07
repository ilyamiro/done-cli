"""Antigravity (agy) integration for --task-now (Neon Medium) and --record (Neon Low)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .db import get_data_dir, get_db, load_config
from .logs import get_logs
from .metrics import get_metric_summary, list_metric_names
from .progression import TIERS, get_profile
from .study_sync import get_study_dir, get_study_overview
from .tasks import add_task, list_tasks

MODEL_TASK_NOW = "gemini-4-neon-medium"
MODEL_RECORD = "gemini-4-neon-low"

TASK_NOW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {
            "type": "string",
            "description": "Concise, actionable title for the ONE task to do right now (max 80 chars).",
        },
        "reason": {
            "type": "string",
            "description": "2-3 sentences explaining why this is the single best task right now given schedule, energy/sleep, gym cadence, emails, study plan, and refusal notes.",
        },
        "category": {
            "type": "string",
            "enum": ["study", "gym", "task", "admin", "personal", "rest"],
        },
        "project": {
            "type": "string",
            "description": "Short project name, e.g. study, gym, personal, school.",
        },
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "description": "2-4 lowercase tags without leading +, e.g. ['study', 'maths'].",
        },
        "tier": {
            "type": "string",
            "enum": ["D", "C", "B", "A", "S"],
            "description": "Difficulty tier: D=Trivial, C=Easy, B=Normal, A=Hard, S=Boss.",
        },
        "priority": {
            "type": "string",
            "enum": ["L", "M", "H"],
        },
        "estimated_minutes": {
            "type": "integer",
            "description": "Estimated duration in minutes.",
        },
        "existing_task_id": {
            "type": ["integer", "null"],
            "description": "If picking an existing user task from done-cli, its integer ID; otherwise null.",
        },
        "note": {
            "type": "string",
            "description": "Concrete next step, specific topic/chapter/problem, or details.",
        },
    },
    "required": [
        "title",
        "reason",
        "category",
        "project",
        "tags",
        "tier",
        "priority",
        "estimated_minutes",
        "existing_task_id",
        "note",
    ],
}


def find_agy_bin() -> str:
    found = shutil.which("agy")
    if found:
        return found
    fallback = Path.home() / ".gemini" / "antigravity-cli" / "bin" / "agy"
    if fallback.exists():
        return str(fallback)
    raise FileNotFoundError("Could not find `agy` binary in PATH or ~/.gemini/antigravity-cli/bin/agy.")


def get_mcp_workdir() -> Path:
    env_dir = os.environ.get("DONE_MCP_WORKDIR")
    if env_dir:
        return Path(env_dir).expanduser()
    cfg_dir = load_config().get("mcp_workdir")
    if cfg_dir:
        return Path(str(cfg_dir)).expanduser()
    return Path.home()


def load_personal_ai_context() -> str:
    """Load optional personal instructions and memory notes from ~/.local/share/done/ (never committed)."""
    parts: list[str] = []
    data_dir = get_data_dir()

    ctx_path = data_dir / "ai_context.md"
    if ctx_path.exists():
        try:
            text = ctx_path.read_text(encoding="utf-8").strip()
            if text:
                parts.append(text)
        except OSError:
            pass

    cfg_mem = load_config().get("memory_dir")
    mem_dir = Path(str(cfg_mem)).expanduser() if cfg_mem else (data_dir / "memory")
    if mem_dir.exists() and mem_dir.is_dir():
        for md_file in sorted(mem_dir.glob("*.md")):
            if md_file.name.lower() == "readme.md":
                continue
            try:
                content = md_file.read_text(encoding="utf-8").strip()
                if content:
                    parts.append(f"--- Memory: {md_file.stem} ---\n{content}")
            except OSError:
                pass

    return "\n\n".join(parts)


def get_done_cli_command() -> str:
    """Return an executable command string to invoke this done-cli from a headless agy shell."""
    argv0 = Path(sys.argv[0])
    if argv0.exists() and os.access(argv0, os.X_OK):
        return str(argv0.resolve())
    found = shutil.which("done-cli")
    if found:
        return found
    return f"{sys.executable} -m done_app.cli"


def get_advisor_notes(limit: int = 15) -> list[dict[str, Any]]:
    conn = get_db()
    rows = conn.execute(
        "SELECT id, timestamp, suggested_task, decision, reason, note, task_id FROM advisor_notes ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_advisor_decision(
    suggested_task: str,
    decision: str,
    reason: str = "",
    task_id: int | None = None,
) -> dict[str, Any]:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if decision == "refused":
        note = f'User refused "{suggested_task}" at {now_str[:16]} because of: {reason}. Take into consideration.'
    else:
        note = f'User accepted "{suggested_task}" at {now_str[:16]}.'

    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO advisor_notes (timestamp, suggested_task, decision, reason, note, task_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (now_str, suggested_task, decision, reason, note, task_id),
    )
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {"id": row_id, "timestamp": now_str, "note": note}


def run_agy_headless(
    prompt: str,
    *,
    model: str,
    json_schema: dict[str, Any] | None = None,
    timeout_seconds: int = 0,
) -> str:
    """Run a single headless `agy -p` turn with full MCP/tool access and shut down on completion."""
    agy_bin = find_agy_bin()
    workdir = get_mcp_workdir()
    cwd = str(workdir) if workdir.exists() else str(Path.home())

    schema_file: str | None = None
    cmd = [
        agy_bin,
        "-p",
        prompt,
        "--model",
        model,
        "--dangerously-skip-permissions",
        "--disable-slash-commands",
        "--print-timeout",
        f"{timeout_seconds}s" if timeout_seconds > 0 else "0s",
    ]
    if json_schema is not None:
        tf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(json_schema, tf)
        tf.close()
        schema_file = tf.name
        cmd.extend(["--output-format", "json", "--json-schema", schema_file])

    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=(timeout_seconds + 30) if timeout_seconds > 0 else None,
        )
    finally:
        if schema_file and os.path.exists(schema_file):
            try:
                os.remove(schema_file)
            except OSError:
                pass

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"agy exited with code {proc.returncode}: {err}")

    return (proc.stdout or "").strip()


def run_agy_interactive(
    prompt: str | None = None,
    *,
    model: str = MODEL_RECORD,
) -> int:
    """Launch a live interactive `agy` session attached to the current TTY with no timeout.

    The conversation is preserved by `agy` and the user can steer it live while it runs.
    """
    agy_bin = find_agy_bin()
    workdir = get_mcp_workdir()
    cwd = str(workdir) if workdir.exists() else str(Path.home())

    cmd = [
        agy_bin,
        "--model",
        model,
        "--dangerously-skip-permissions",
    ]
    if prompt:
        cmd.extend(["-i", prompt])

    proc = subprocess.run(cmd, cwd=cwd)
    return proc.returncode


def _parse_json_dict(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    # Strip markdown fences or locate outermost {...}
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        data = json.loads(text[start : end + 1])
        if isinstance(data, dict):
            return data
    raise ValueError(f"Could not parse JSON from agy response:\n{text[:500]}")


def _extract_json_object(raw: str) -> dict[str, Any]:
    """Parse JSON from agy output, unwrapping `--output-format json` envelopes and tolerating noise."""
    data = _parse_json_dict(raw)

    if isinstance(data.get("structured_output"), dict):
        return data["structured_output"]

    if "conversation_id" in data and ("response" in data or "status" in data):
        resp = data.get("response")
        if isinstance(resp, dict):
            return resp
        if isinstance(resp, str) and resp.strip():
            return _parse_json_dict(resp)
        status = data.get("status", "UNKNOWN")
        err = data.get("error") or ""
        detail = f": {err}" if err else ""
        raise ValueError(f"agy returned status {status} without structured output{detail}")

    return data


def _build_local_context() -> str:
    """Gather all local done-cli + study context into a compact, structured text block."""
    now = datetime.now().astimezone()
    tz_label = now.strftime("%Z (UTC%z)")
    sections: list[str] = [
        f"CURRENT LOCAL TIME: {now.strftime('%Y-%m-%d (%A) %H:%M')} {tz_label}"
    ]

    # 1. RPG Profile
    prof = get_profile()
    sections.append(
        f"USER PROFILE: Level {prof['level']} ({prof['rank']}), XP {prof['xp']}/{prof['xp_required']}, "
        f"Gold {prof['gold']}G, Daily Streak {prof['daily_streak']}d, Today's Combo {prof['combo_count']} completions."
    )

    # 2. Recent activity logs (last 3 days)
    logs = get_logs(days=3)
    if logs:
        log_lines = [f"  - [{ts}] {msg}" for _, ts, msg in logs[-25:]]
        sections.append("RECENT DONE-CLI ACTIVITY LOGS (last 3 days):\n" + "\n".join(log_lines))
    else:
        sections.append("RECENT DONE-CLI ACTIVITY LOGS: (none in last 3 days)")

    # 3. User's own pending tasks
    tasks = list_tasks(include_completed=False)
    if tasks:
        t_lines = []
        for t in tasks:
            kind = "DAILY" if t["is_daily"] else "TASK"
            st = "DONE_TODAY" if t["done_today"] else "PENDING"
            due = f" due:{t['due_date']}" if t["due_date"] else ""
            tags = f" [{t['tags']}]" if t["tags"] else ""
            t_lines.append(
                f"  - #{t['id']} ({kind}, {st}, Tier {t['tier']}, Pri {t['priority']}{due}{tags}): {t['title']}"
            )
        sections.append("USER'S OWN TASKS IN DONE-CLI:\n" + "\n".join(t_lines))
    else:
        sections.append("USER'S OWN TASKS IN DONE-CLI: (none pending)")

    # 4. Metrics snapshot (weight, sleep, etc.)
    metric_names = list_metric_names()
    if metric_names:
        m_lines = []
        for m in metric_names[:8]:
            s = get_metric_summary(m["name"])
            u = f" {s['unit']}" if s.get("unit") else ""
            m_lines.append(f"  - {m['name']}: latest {s['latest']}{u} on {s['latest_ts'][:10]} (count={s['count']})")
        sections.append("TRACKED METRICS:\n" + "\n".join(m_lines))

    # 5. Study plan & goals (if configured)
    study = get_study_overview()
    if study.get("found"):
        s_lines = [
            f"  Mock exams: {study.get('mock_start')} to {study.get('mock_end')} ({study.get('days_to_mocks')} days away)"
        ]
        for subj in study.get("subjects", []):
            prog = f" [{subj['done_items']}/{subj['total_items']} items]" if subj["total_items"] else ""
            hint = f" | Next: {subj['next_hint']}" if subj["next_hint"] else ""
            s_lines.append(
                f"  - {subj['name']} (weight={subj['weight']}{prog}): Goal: {subj['goal']}{hint}"
            )
        if study.get("weak_due"):
            s_lines.append(f"  - Weak / due for spaced review: {', '.join(study['weak_due'])}")
        sections.append(f"STUDY PLAN ({get_study_dir()}):\n" + "\n".join(s_lines))

    # 6. Refusal / Advisor Notes (critical!)
    notes = get_advisor_notes(limit=15)
    if notes:
        n_lines = [f"  - {n['note']}" for n in notes]
        sections.append("PREVIOUS ADVISOR NOTES & USER REFUSALS (MUST RESPECT):\n" + "\n".join(n_lines))

    return "\n\n".join(sections)


def recommend_task_now() -> dict[str, Any]:
    """Call Gemini 4 Neon (Medium) via headless `agy -p` to pick ONE task to do right now."""
    local_ctx = _build_local_context()
    personal_ctx = load_personal_ai_context()
    personal_block = (
        f"\nUSER'S PERSONAL RULES & MCP PREFERENCES (~/.local/share/done/ai_context.md):\n{personal_ctx}\n"
        if personal_ctx
        else ""
    )

    prompt = f"""You are the user's personal executive-function advisor inside `done-cli`.
Your job is to decide the SINGLE BEST task for the user to do RIGHT NOW.

Think holistically across the user's whole life — DO NOT tunnel-vision on studying or work alone. The best task right now might be going to the gym, eating a proper meal, stretching, taking a real break/relaxing, running an errand, working on a personal project, OR doing homework/exam prep, depending on the time of day, recent activity, sleep/energy, and upcoming schedule.

Before deciding, use any available MCP tools in your session (calendar, school schedule for today AND tomorrow, emails, workout/habit logs, tasks, memory) to check the user's live context for right now, and weigh it against:
- The user's current schedule AND tomorrow's classes/homework (never recommend something impossible if they are currently in a class or meeting)
- Physical and mental state: time of day, meals, movement/gym, stretching, and genuine rest/recovery
- The user's own pending tasks in `done-cli`
- Any study plan, goals, and weak topics listed below (balanced against the rest of life, not treated as the only category)
- Their recent completed activities and tracked metrics so you don't repeat what they just did
- Any previous refusal notes and learned preferences below (respect them and adapt to what suits the user and WHEN).
{personal_block}
Here is the local snapshot already gathered from `done-cli`:

{local_ctx}

Pick ONE concrete, specific, realistic task the user should do right now.
- If picking an existing task from the user's `done-cli` list, set `existing_task_id` to its integer ID.
- Otherwise set `existing_task_id` to null and give a crisp, actionable `title` and `note`.
- Return ONLY the JSON matching the requested schema."""

    raw = run_agy_headless(
        prompt,
        model=MODEL_TASK_NOW,
        json_schema=TASK_NOW_SCHEMA,
        timeout_seconds=0,
    )
    data = _extract_json_object(raw)
    # Normalize fields safely
    tier = str(data.get("tier", "B")).upper()
    if tier not in TIERS:
        tier = "B"
    pri = str(data.get("priority", TIERS[tier]["priority"])).upper()
    if pri not in ("L", "M", "H"):
        pri = TIERS[tier]["priority"]
    tags = [str(t).strip().lower().lstrip("+") for t in (data.get("tags") or []) if str(t).strip()]
    return {
        "title": str(data.get("title", "Focus session")).strip(),
        "reason": str(data.get("reason", "")).strip(),
        "category": str(data.get("category", "personal")).strip(),
        "project": str(data.get("project", "")).strip(),
        "tags": tags,
        "tier": tier,
        "priority": pri,
        "estimated_minutes": int(data.get("estimated_minutes") or 30),
        "existing_task_id": data.get("existing_task_id"),
        "note": str(data.get("note", "")).strip(),
    }


def accept_recommendation(rec: dict[str, Any]) -> dict[str, Any]:
    """Add the recommended task to done-cli (or reference existing_task_id) and log acceptance."""
    existing_id = rec.get("existing_task_id")
    if isinstance(existing_id, int):
        # Verify task exists and is pending
        pending_ids = {t["id"] for t in list_tasks(include_completed=False)}
        if existing_id in pending_ids:
            save_advisor_decision(rec["title"], "accepted", task_id=existing_id)
            return {"created": False, "task_id": existing_id, "title": rec["title"]}

    tokens = [rec["title"]]
    if rec.get("project"):
        tokens.append(f"project:{rec['project']}")
    for tag in rec.get("tags", []):
        tokens.append(f"+{tag}")
    tokens.append(f"tier:{rec['tier']}")
    tokens.append(f"pri:{rec['priority']}")

    note_parts = []
    if rec.get("note"):
        note_parts.append(rec["note"])
    if rec.get("reason"):
        note_parts.append(f"Why now: {rec['reason']}")

    task = add_task(" ".join(tokens), note=" | ".join(note_parts))
    save_advisor_decision(rec["title"], "accepted", task_id=task["id"])
    return {"created": True, "task_id": task["id"], "task": task, "title": task["title"]}


def refuse_recommendation(rec: dict[str, Any], reason: str) -> dict[str, Any]:
    """Record a refusal note so future --task-now calls take it into consideration."""
    clean_reason = reason.strip() or "user declined"
    return save_advisor_decision(rec["title"], "refused", reason=clean_reason)


def build_task_now_prompt(user_prompt: str = "") -> str:
    """Build a pre-prompt for a live interactive `agy -i` --task-now session."""
    local_ctx = _build_local_context()
    personal_ctx = load_personal_ai_context()
    done_cmd = get_done_cli_command()
    personal_block = (
        f"\nUSER'S PERSONAL RULES & MCP PREFERENCES (~/.local/share/done/ai_context.md):\n{personal_ctx}\n"
        if personal_ctx
        else ""
    )
    user_block = f"USER NOTE FOR RIGHT NOW:\n{user_prompt.strip()}\n\n" if user_prompt.strip() else ""

    return (
        f"{user_block}"
        f"You are the user's personal executive-function advisor inside `done-cli`.\n"
        f"Your job is to decide the SINGLE BEST task for the user to do RIGHT NOW.\n\n"
        f"Think holistically across the user's whole life — DO NOT focus on studying or work alone. "
        f"The right recommendation might be eating, stretching, relaxing/decompressing, going to the gym, "
        f"an errand, coding/personal projects, OR homework/exam prep, depending on time of day, energy, and context.\n\n"
        f"Before deciding, use any available MCP tools in your session (calendar, school schedule for today AND tomorrow, "
        f"emails, workout/habit logs, tasks, memory) to check the user's live context for right now, and weigh it against:\n"
        f"- The user's current schedule AND tomorrow's actual classes/homework (never recommend something impossible if they are in class or a meeting)\n"
        f"- Physical and mental needs right now (time of day, meals, gym/movement, stretching, genuine rest)\n"
        f"- The user's own pending tasks in `done-cli`\n"
        f"- Any study plan, goals, and weak topics listed below (balanced against the rest of life)\n"
        f"- Their recent completed activities and tracked metrics so you don't repeat what they just did\n"
        f"- Any previous refusal notes and learned preferences below.\n"
        f"{personal_block}\n"
        f"Here is the local snapshot already gathered from `done-cli`:\n\n"
        f"{local_ctx}\n\n"
        f"Recommend ONE concrete, specific, realistic task to do right now. Follow the user's preferred output format "
        f"in `ai_context.md` strictly (keep it brief: Task, Estimated time, Difficulty D/C/B/A/S, `#ID` if existing, and ask to accept or swap; "
        f"do not pad with negative check summaries).\n"
        f"REFUSAL & LEARNING RULE: Whenever the user declines a recommendation and gives a reason, reflect carefully on what it reveals "
        f"about what suits them and WHEN (energy, timing, habits, false signals in tools), and update `~/.local/share/done/ai_context.md` "
        f"with clear, structured notes before proposing the next task.\n"
        f"When they accept or ask to update tasks/logs, you can run `done-cli` directly:\n"
        f"- `{done_cmd} --add \"<Title> +tag project:name tier:B pri:M\" --note \"<details>\"`\n"
        f"- `{done_cmd} --done <ID>`\n"
        f"- `{done_cmd} \"<activity>\"`"
    )


def task_now_with_ai(user_prompt: str = "") -> int:
    """Open a live interactive Gemini 4 Neon (Medium) `agy` session pre-prompted for --task-now."""
    initial_prompt = build_task_now_prompt(user_prompt)
    return run_agy_interactive(initial_prompt, model=MODEL_TASK_NOW)


def build_record_prompt(user_prompt: str) -> str:
    """Build a crisp initial prompt for a live interactive `agy -i` record session."""
    now = datetime.now().astimezone()
    tz_label = now.strftime("%Z (UTC%z)")
    done_cmd = get_done_cli_command()
    data_dir = get_data_dir()

    return (
        f"{user_prompt}\n\n"
        f"[done-cli --record context | {now.strftime('%Y-%m-%d (%A) %H:%M')} {tz_label}]\n"
        f"Decide the best place(s) to log, track, or schedule the request above and execute the tools directly:\n"
        f"- done-cli shell tools (`{done_cmd}`): "
        f"`{done_cmd} \"<activity>\"`, "
        f"`{done_cmd} --add \"<Title> +tag project:name tier:B due:YYYY-MM-DD\"`, "
        f"`{done_cmd} --done <ID>`, "
        f"`{done_cmd} --weight <kg> --note \"<note>\"`, "
        f"`{done_cmd} --metric <name> <value> --unit \"<unit>\" --note \"<note>\"`.\n"
        f"- Loaded MCP tools (calendar, tasks, workout/life logs, memory) in this workspace.\n"
        f"- Personal preferences & memory live in `{data_dir}/ai_context.md` and `{data_dir}/memory/*.md` (check calendar/reminder rules if creating events)."
    )


def record_with_ai(user_prompt: str = "") -> int:
    """Open a live interactive Gemini 4 Neon (Low) `agy` session so the user can steer it in real time."""
    initial_prompt = build_record_prompt(user_prompt) if user_prompt.strip() else None
    return run_agy_interactive(initial_prompt, model=MODEL_RECORD)
