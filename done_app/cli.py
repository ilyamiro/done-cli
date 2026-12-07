"""Unified CLI for done-cli: quick logging, tasks, gamified progression, metrics, OKOK import, study sync, and TUI."""

from __future__ import annotations

import argparse
import sys

from .ai import (
    accept_recommendation,
    get_advisor_notes,
    recommend_task_now,
    record_with_ai,
    task_now_with_ai,
)
from .habits import (
    add_habit,
    checkin_habit,
    delete_habit,
    format_habit_history,
    format_habits_table,
    get_habit_history,
    list_habits,
    log_slip,
)
from .importer import import_okok_xls
from .logs import clear_logs, delete_entry, format_stats, format_timeline, get_logs, log_action
from .metrics import format_metric_history_cli, list_metric_names, log_metric
from .progression import (
    PERKS,
    SHOP_ITEMS,
    TIERS,
    buy_shop_item,
    get_profile,
    get_tag_attributes,
    upgrade_level,
    upgrade_perk,
)
from .study_sync import sync_study_quests
from .tasks import add_task, complete_task, delete_task, list_tasks, update_task_settings


def _print_profile() -> None:
    p = get_profile()
    ratio = min(1.0, p["xp"] / p["xp_required"]) if p["xp_required"] else 1.0
    filled = int(round(ratio * 24))
    bar = "█" * filled + "░" * (24 - filled)
    ready = "  [UPGRADE READY! Run: done-cli --upgrade]" if p["can_upgrade"] else ""
    print(f"Level {p['level']} — {p['rank']}{ready}")
    print(f"XP: [{bar}] {p['xp']}/{p['xp_required']} (Total: {p['total_xp']})")
    print(
        f"Gold: {p['gold']}G  |  Skill Points: {p['skill_points']}  |  "
        f"XP Mult: {p['multiplier']:.2f}x  |  Combo: {p['combo_mult']:.2f}x ({p['combo_count']} today)"
    )
    print(
        f"Daily Streak: {p['daily_streak']}d (Best: {p['best_daily_streak']}d)  |  "
        f"Perfect Days: {p['perfect_days']}  |  Streak Shields: {p['streak_shields']}"
    )
    attrs = get_tag_attributes()
    if attrs:
        print("\nRPG Tag Attributes:")
        for a in attrs[:8]:
            print(f"  +{a['tag']:<12} Lv {a['level']:<2} ({a['total_xp']} XP)")
    print("\nPerks (spend SP with --perk <id>):")
    for perk in PERKS:
        rk = p["perks"].get(perk.perk_id, 0)
        print(f"  {perk.perk_id:<16} {perk.name:<16} Rank {rk}/{perk.max_rank}  ({perk.effect_per_rank})")
    print("\nArmory Shop (buy with --buy <id>):")
    for item in SHOP_ITEMS:
        print(f"  {item.item_id:<16} {item.name:<22} {item.cost:>3}G  ({item.effect})")


def _print_tasks(daily_only: bool = False, tag: str | None = None, project: str | None = None) -> None:
    tasks = list_tasks(daily_only=daily_only, tag_filter=tag, project_filter=project)
    if not tasks:
        print("No pending quests. Add one with: done-cli --add \"Title +tag +daily tier:A\"")
        return
    print(f"{'ID':>3}  {'Type':<5}  {'Tier':<4}  {'St':<4}  {'Streak':<6}  {'Reward':<13}  {'Project':<8}  {'Quest'}")
    print("-" * 86)
    for t in tasks:
        kind = "DAILY" if t["is_daily"] else "QUEST"
        st = "DONE" if t["done_today"] else "TODO"
        streak = f"{t['active_streak']}d" if t["is_daily"] else "-"
        rew = f"+{t['xp_reward']}XP/{t['gold_reward']}G"
        tags = " ".join(f"+{x}" for x in t["tags"].split(",") if x)
        title_str = f"{t['title']}  [{tags}]" if tags else t["title"]
        print(
            f"{t['id']:>3}  {kind:<5}  [{t['tier']}]   {st:<4}  {streak:<6}  {rew:<13}  {(t['project'] or '-'):<8}  {title_str}"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="done-cli",
        description="Gamified activity logger, Taskwarrior-style quest manager, metric tracker, and TUI.",
    )
    # TUI
    parser.add_argument("--tui", action="store_true", help="Launch the interactive TUI (default when no args given)")

    # Classic activity log flags
    parser.add_argument("--delete", dest="delete_id", type=int, metavar="ID", help="Delete an activity log entry")
    parser.add_argument("--clear", action="store_true", help="Clear activity logs")
    parser.add_argument("--stats", action="store_true", help="Show tabular activity logs")
    parser.add_argument("--timeline", action="store_true", help="Show 24h ASCII activity timeline")
    parser.add_argument("--from", dest="from_date", type=str, help="Start date (DD.MM.YYYY or YYYY-MM-DD)")
    parser.add_argument("--until", dest="until_date", type=str, help="End date (DD.MM.YYYY or YYYY-MM-DD)")

    # Metrics & OKOK importer
    parser.add_argument("--weight", type=float, metavar="KG", help="Log your weight in kg (e.g. --weight 75.0)")
    parser.add_argument("--weight-history", action="store_true", help="Show weight history & terminal trend chart")
    parser.add_argument("--metric", nargs=2, metavar=("NAME", "VALUE"), help="Log any numeric metric (e.g. --metric sleep 7.5)")
    parser.add_argument("--unit", type=str, default=None, help="Optional unit for --metric")
    parser.add_argument("--note", type=str, default="", help="Optional note for metric or task edit")
    parser.add_argument("--history", nargs="?", const="weight", metavar="METRIC", help="Show history & chart for a metric (default: weight)")
    parser.add_argument("--metrics", action="store_true", help="List all tracked metrics")
    parser.add_argument("--import-okok", metavar="XLS_PATH", help="Import weight & body composition history from an OKOK .xls file")

    # Tasks & AI Advisor
    parser.add_argument("--task-now", nargs="*", metavar="TEXT", help="Open a live interactive Gemini 4 Neon (Medium) agy session pre-prompted to pick ONE task to do right now (add --auto for headless auto-accept)")
    parser.add_argument("--auto", action="store_true", help="With --task-now, automatically accept and add the recommended task without prompting")
    parser.add_argument("--advisor-notes", action="store_true", help="Show saved --task-now refusal & acceptance notes")
    parser.add_argument("--record", nargs="*", metavar="TEXT", help="Open a live interactive Gemini 4 Neon (Low) agy session with your prompt so you can steer it")
    parser.add_argument("--tasks", action="store_true", help="List your pending quests and daily habits")
    parser.add_argument("--daily", action="store_true", help="Filter to daily quests (with --tasks) or mark new task as daily (with --add)")
    parser.add_argument("--add", dest="add_task_str", type=str, metavar="QUEST", help="Add a Taskwarrior-style quest")
    parser.add_argument("--done", dest="complete_id", type=int, metavar="TASK_ID", help="Complete a task/daily quest and earn XP & Gold")
    parser.add_argument("--rm-task", dest="rm_task_id", type=int, metavar="TASK_ID", help="Delete a task")
    parser.add_argument("--edit-task", dest="edit_task_id", type=int, metavar="TASK_ID", help="Edit gamified settings of a task")
    parser.add_argument("--tier", type=str, choices=list(TIERS.keys()), help="Set quest tier (D/C/B/A/S) with --edit-task")
    parser.add_argument("--pri", type=str, choices=["L", "M", "H"], help="Set priority with --edit-task")
    parser.add_argument("--xp", type=int, help="Set custom XP reward with --edit-task")
    parser.add_argument("--gold", type=int, help="Set custom Gold reward with --edit-task")
    parser.add_argument("--project", type=str, default=None, help="Project filter (with --tasks) or setter (with --edit-task)")
    parser.add_argument("--tag", type=str, default=None, help="Tag filter (with --tasks) or comma-separated tags (with --edit-task)")
    parser.add_argument("--due", type=str, default=None, help="Due date with --edit-task")
    parser.add_argument("--sync-study", action="store_true", help="Sync everyday study quests from configured study_dir")

    # Habits (quit / "free from X" & build new habits)
    parser.add_argument("--habits", action="store_true", help="List all tracked quit ('free from X') and build habits")
    parser.add_argument("--quit", dest="quit_habit", type=str, metavar="NAME", help="Start tracking a 'free from X' quit habit")
    parser.add_argument("--build", dest="build_habit", type=str, metavar="NAME", help="Start tracking a new habit to build")
    parser.add_argument("--slip", dest="slip_habit", type=str, metavar="ID_OR_NAME", help="Log a slip on a quit habit (records streak & resets clock; pair with --note)")
    parser.add_argument("--checkin", dest="checkin_habit", type=str, metavar="ID_OR_NAME", help="Log today's check-in for a build or quit habit (+XP, +Gold)")
    parser.add_argument("--habit-history", dest="habit_history", type=str, metavar="ID_OR_NAME", help="Show event history (starts, slips, check-ins) for a habit")
    parser.add_argument("--rm-habit", dest="rm_habit", type=str, metavar="ID_OR_NAME", help="Delete a tracked habit")

    # Progression & Armory
    parser.add_argument("--profile", "--level", dest="show_profile", action="store_true", help="Show RPG level, XP, Gold, perks, and shop")
    parser.add_argument("--upgrade", action="store_true", help="Upgrade your character level when XP is full")
    parser.add_argument("--perk", dest="upgrade_perk_id", type=str, metavar="PERK_ID", help="Spend 1 Skill Point to rank up a perk")
    parser.add_argument("--buy", dest="buy_item_id", type=str, metavar="ITEM_ID", help="Buy an item from the Armory with Gold")

    # Positional message for classic `done-cli <message>`
    parser.add_argument("message", nargs="*", type=str, help="Activity message to log")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Metrics
    if args.import_okok:
        res = import_okok_xls(args.import_okok)
        print(
            f"Imported {res['imported']} weight measurements ({res['skipped']} duplicates skipped) "
            f"from {res['file']} [{res['date_min']} .. {res['date_max']}]."
        )
        return 0

    if args.weight is not None:
        res = log_metric("weight", args.weight, note=args.note)
        delta_s = f" ({res['delta']:+.1f} kg vs previous)" if res["delta"] is not None else ""
        xp = res["xp"]
        up = "  ★ LEVEL UPGRADE READY (--upgrade)!" if xp["can_upgrade"] else ""
        print(f"Logged weight: {res['value']:.1f} kg{delta_s}  |  +{xp['earned']} XP, +{xp['gold_earned']}G{up}")
        return 0

    if args.metric:
        name, val_str = args.metric
        try:
            val = float(val_str.replace(",", "."))
        except ValueError:
            print(f"Invalid numeric value: {val_str}", file=sys.stderr)
            return 1
        res = log_metric(name, val, unit=args.unit, note=args.note)
        unit_s = f" {res['unit']}" if res["unit"] else ""
        delta_s = f" ({res['delta']:+.2g})" if res["delta"] is not None else ""
        xp = res["xp"]
        print(f"Logged {res['name']}: {res['value']:g}{unit_s}{delta_s}  |  +{xp['earned']} XP, +{xp['gold_earned']}G")
        return 0

    if args.weight_history:
        print(format_metric_history_cli("weight"))
        return 0

    if args.history is not None:
        print(format_metric_history_cli(args.history))
        return 0

    if args.metrics:
        items = list_metric_names()
        if not items:
            print("No metrics logged yet. Try: done-cli --weight 75.0")
            return 0
        for m in items:
            u = f" {m['unit']}" if m["unit"] else ""
            print(f"{m['name']:<14} latest: {m['latest']:g}{u}  ({m['count']} entries, last {m['last_ts'][:10]})")
        return 0

    # AI Advisor (--task-now) & Autonomous Recorder (--record)
    if args.advisor_notes:
        notes = get_advisor_notes(limit=20)
        if not notes:
            print("No advisor notes recorded yet.")
            return 0
        for n in notes:
            print(f"#{n['id']:<3} {n['note']}")
        return 0

    if args.record is not None:
        prompt_text = " ".join(args.record).strip()
        try:
            return record_with_ai(prompt_text)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if args.task_now is not None:
        prompt_text = " ".join(args.task_now).strip()
        if not args.auto:
            try:
                return task_now_with_ai(prompt_text)
            except Exception as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1

        print("Analyzing your logs, tasks, metrics, schedule, and MCP context with Gemini 4 Neon (Medium)...")
        try:
            rec = recommend_task_now()
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        tier_info = TIERS[rec["tier"]]
        tags_s = " ".join(f"+{t}" for t in rec["tags"])
        print()
        print("=" * 72)
        print(f"TASK NOW  [{rec['tier']} - {tier_info['name']}]  (~{rec['estimated_minutes']} min)  +{tier_info['xp']} XP / +{tier_info['gold']}G")
        print(f"  {rec['title']}")
        if rec["project"] or tags_s:
            print(f"  Project: {rec['project'] or '-'}   Tags: {tags_s or '-'}")
        if rec["existing_task_id"]:
            print(f"  (Matches your existing Task #{rec['existing_task_id']})")
        print()
        print(f"Why now: {rec['reason']}")
        if rec["note"]:
            print(f"Details: {rec['note']}")
        print("=" * 72)

        acc = accept_recommendation(rec)
        if acc["created"]:
            print(f"Added Quest #{acc['task_id']} [{rec['tier']}]: {acc['title']}")
        else:
            print(f"Selected existing Quest #{acc['task_id']}: {acc['title']}")
        return 0

    # Study sync
    if args.sync_study:
        res = sync_study_quests()
        if res["ok"]:
            print(
                f"Synced study plan: {res['created']} created, {res['updated']} updated "
                f"({res['subjects']} subjects, {res['weak_topics']} weak topics, {res['days_to_mocks']}d to mocks)."
            )
            return 0
        print(res["message"], file=sys.stderr)
        return 1

    # Tasks
    if args.add_task_str:
        t = add_task(args.add_task_str, force_daily=args.daily, note=args.note)
        kind = "Daily Quest" if t["is_daily"] else "Quest"
        print(f"Added {kind} #{t['id']} [{t['tier']}]: {t['title']} (+{t['xp_reward']} XP / +{t['gold_reward']}G)")
        return 0

    if args.complete_id is not None:
        res = complete_task(args.complete_id)
        if not res["ok"]:
            print(res["message"], file=sys.stderr)
            return 1
        xp = res["xp"]
        streak_s = f" (streak {res['streak']}d)" if res["is_daily"] else ""
        print(f"Completed #{res['task_id']} '{res['title']}'{streak_s}: +{xp['earned']} XP, +{xp['gold_earned']}G (x{xp['multiplier']:.2f})")
        if res.get("perfect_day"):
            print("PERFECT DAY BONUS! All daily quests completed: +100 XP, +50G!")
        for ach in xp.get("achievements", []):
            print(f"Achievement Unlocked: {ach.name} (+{ach.xp_reward} XP, +{ach.gold_reward}G)")
        if xp["can_upgrade"]:
            print(f"LEVEL UPGRADE READY! Run `done-cli --upgrade` to reach Level {xp['level'] + 1}!")
        return 0

    if args.edit_task_id is not None:
        updated = update_task_settings(
            args.edit_task_id,
            tier=args.tier,
            priority=args.pri,
            xp_reward=args.xp,
            gold_reward=args.gold,
            project=args.project,
            tags=args.tag,
            due_date=args.due,
            note=args.note if args.note else None,
            is_daily=True if args.daily else None,
            auto_scale_rewards=(args.tier is not None and args.xp is None and args.gold is None),
        )
        if not updated:
            print(f"Task #{args.edit_task_id} not found.", file=sys.stderr)
            return 1
        print(f"Updated Quest #{updated['id']}: [{updated['tier']}] {updated['title']} (+{updated['xp_reward']}XP / +{updated['gold_reward']}G)")
        return 0

    if args.rm_task_id is not None:
        if delete_task(args.rm_task_id):
            print(f"Deleted task #{args.rm_task_id}.")
            return 0
        print(f"Task #{args.rm_task_id} not found.", file=sys.stderr)
        return 1

    if args.tasks:
        _print_tasks(daily_only=args.daily, tag=args.tag, project=args.project)
        return 0

    # Habits
    if args.quit_habit:
        h = add_habit(args.quit_habit, kind="quit", note=args.note)
        print(f"Started Habit #{h['id']} — Free from {h['name']} (clock running, next goal: {h['next_milestone_days']}d).")
        return 0

    if args.build_habit:
        h = add_habit(args.build_habit, kind="build", note=args.note)
        print(f"Started Habit #{h['id']} — Building: {h['name']} (log daily with: done-cli --checkin {h['id']}).")
        return 0

    if args.slip_habit:
        res = log_slip(args.slip_habit, note=args.note)
        if not res["ok"]:
            print(res["message"], file=sys.stderr)
            return 1
        h = res["habit"]
        print(
            f"Logged slip on Habit #{h['id']} (Free from {h['name']}). "
            f"Previous run: {res['previous_run_str']} | Best: {res['best_str']} | Slips: {res['slips_count']}. "
            f"Clock restarted."
        )
        return 0

    if args.checkin_habit:
        res = checkin_habit(args.checkin_habit, note=args.note)
        if not res["ok"]:
            print(res["message"], file=sys.stderr)
            return 1
        h = res["habit"]
        xp = res["xp"]
        label = f"Free from {h['name']} ({h['elapsed_str']})" if h["kind"] == "quit" else f"{h['name']} (streak {h['elapsed_str']})"
        print(f"Checked in Habit #{h['id']} — {label}: +{xp['earned']} XP, +{xp['gold_earned']}G")
        if xp["can_upgrade"]:
            print(f"LEVEL UPGRADE READY! Run `done-cli --upgrade` to reach Level {xp['level'] + 1}!")
        return 0

    if args.habit_history:
        res = get_habit_history(args.habit_history)
        if not res["ok"]:
            print(res["message"], file=sys.stderr)
            return 1
        print(format_habit_history(res))
        return 0

    if args.rm_habit:
        res = delete_habit(args.rm_habit)
        if not res["ok"]:
            print(res["message"], file=sys.stderr)
            return 1
        print(f"Deleted Habit #{res['id']} ({res['name']}).")
        return 0

    if args.habits:
        print(format_habits_table(list_habits()))
        return 0

    # Progression
    if args.upgrade:
        res = upgrade_level()
        if not res["upgraded"]:
            print(res["message"])
            return 0
        print(
            f"LEVEL UP! Level {res['old_level']} -> Level {res['new_level']} ({res['new_rank']})!\n"
            f"Rewards: +{res['skill_points_gained']} Skill Point(s), +{res['gold_bonus']}G, XP Multiplier now {res['new_multiplier']:.2f}x"
        )
        if res["shield_bonus"]:
            print(f"Bonus: +{res['shield_bonus']} Streak Shield!")
        for m in res["milestones"]:
            print(f"Milestone Unlocked: {m.title} — {m.description}")
        return 0

    if args.upgrade_perk_id:
        res = upgrade_perk(args.upgrade_perk_id)
        print(res["message"])
        return 0 if res["ok"] else 1

    if args.buy_item_id:
        res = buy_shop_item(args.buy_item_id)
        print(res["message"])
        return 0 if res["ok"] else 1

    if args.show_profile:
        _print_profile()
        return 0

    # Classic activity log operations
    if args.delete_id is not None:
        if delete_entry(args.delete_id):
            print(f"Deleted entry {args.delete_id}.")
        else:
            print(f"No entry found with ID {args.delete_id}.")
        return 0

    if args.clear:
        deleted = clear_logs(args.from_date, args.until_date)
        if deleted is None:
            print("Operation cancelled.")
        else:
            print(f"Deleted {deleted} entries.")
        return 0

    if args.timeline:
        rows = get_logs(args.from_date, args.until_date)
        print(format_timeline(rows))
        return 0

    if args.stats or args.from_date or args.until_date:
        rows = get_logs(args.from_date, args.until_date)
        print(format_stats(rows))
        return 0

    if args.message:
        msg = " ".join(args.message)
        res = log_action(msg)
        xp = res["xp"]
        up = "  ★ LEVEL UPGRADE READY!" if xp["can_upgrade"] else ""
        print(f"Logged: {msg}  (+{xp['earned']} XP){up}")
        return 0

    # Default (no arguments) or --tui -> launch Textual TUI
    from .tui import run_tui
    run_tui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
