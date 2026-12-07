"""Gamified RPG progression system: XP, Gold, levels, upgrades, perks, shop, achievements, themes, and tag stats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .db import get_db


# Quest Tiers: gamified difficulty ratings
TIERS: dict[str, dict[str, Any]] = {
    "D": {"name": "Trivial", "xp": 15, "gold": 5, "color": "#a9b1d6", "priority": "L"},
    "C": {"name": "Easy", "xp": 25, "gold": 10, "color": "#9ece6a", "priority": "L"},
    "B": {"name": "Normal", "xp": 40, "gold": 18, "color": "#7aa2f7", "priority": "M"},
    "A": {"name": "Hard", "xp": 70, "gold": 32, "color": "#e0af68", "priority": "H"},
    "S": {"name": "Boss", "xp": 130, "gold": 65, "color": "#f7768e", "priority": "H"},
}
TIER_ORDER = ["D", "C", "B", "A", "S"]

PRIORITY_TO_TIER = {"L": "C", "M": "B", "H": "A"}


RANKS: list[tuple[int, str]] = [
    (50, "Transcendent"),
    (40, "Mythic"),
    (30, "Ascendant"),
    (25, "Grandmaster"),
    (20, "Master"),
    (16, "Veteran"),
    (13, "Specialist"),
    (10, "Tactician"),
    (7, "Vanguard"),
    (5, "Disciplined"),
    (3, "Tracker"),
    (2, "Apprentice"),
    (1, "Initiate"),
]


@dataclass(frozen=True)
class Milestone:
    level: int
    title: str
    description: str
    theme_unlock: str | None = None


MILESTONES: list[Milestone] = [
    Milestone(1, "First Steps", "Base progression unlocked, 1.00x XP & Gold rate.", "obsidian"),
    Milestone(2, "Amber Terminal", "Unlocks Amber Terminal theme and +1 free Streak Shield.", "amber"),
    Milestone(3, "Daily Combo", "+25% bonus XP on your 3rd+ daily quest completed in a day."),
    Milestone(4, "Emerald Matrix", "Unlocks Emerald Matrix theme and +10% Gold from quests.", "emerald"),
    Milestone(5, "Disciplined Aura", "+10% permanent global XP boost and +2 bonus Skill Points."),
    Milestone(6, "Nord Frost", "Unlocks Nord Frost theme and +1 free Streak Shield.", "nord"),
    Milestone(8, "Cyber Neon", "Unlocks Cyber Neon theme and 2x XP for logging health metrics.", "cyber"),
    Milestone(10, "Tactician's Crown", "Unlocks Crimson Forge theme, +20% global XP, and +2 Skill Points.", "crimson"),
    Milestone(15, "Gold Sovereign", "Unlocks Gold Sovereign theme, +30% global XP, and +25% Gold.", "gold"),
]


@dataclass(frozen=True)
class PerkDef:
    perk_id: str
    name: str
    max_rank: int
    description: str
    effect_per_rank: str


PERKS: list[PerkDef] = [
    PerkDef(
        perk_id="momentum",
        name="Momentum",
        max_rank=5,
        description="Earn more XP from daily recurring quests.",
        effect_per_rank="+10% daily quest XP per rank",
    ),
    PerkDef(
        perk_id="deep_focus",
        name="Deep Focus",
        max_rank=5,
        description="Earn more XP from Hard (A) and Boss (S) quests.",
        effect_per_rank="+15% A/S-tier quest XP per rank",
    ),
    PerkDef(
        perk_id="iron_streak",
        name="Iron Streak",
        max_rank=5,
        description="Increases the maximum streak XP bonus on daily habits.",
        effect_per_rank="+10% max streak bonus per rank",
    ),
    PerkDef(
        perk_id="midas_touch",
        name="Midas Touch",
        max_rank=5,
        description="Earn more Gold from every completed quest and log.",
        effect_per_rank="+15% Gold earned per rank",
    ),
    PerkDef(
        perk_id="quantified_self",
        name="Quantified Self",
        max_rank=5,
        description="Earn bonus XP whenever you log weight or other metrics.",
        effect_per_rank="+10 XP per metric log per rank",
    ),
    PerkDef(
        perk_id="chronicler",
        name="Chronicler",
        max_rank=5,
        description="Earn bonus XP when logging daily activities.",
        effect_per_rank="+5 XP per activity log per rank",
    ),
]
PERK_MAP: dict[str, PerkDef] = {p.perk_id: p for p in PERKS}


@dataclass(frozen=True)
class ShopItem:
    item_id: str
    name: str
    cost: int
    description: str
    effect: str


SHOP_ITEMS: list[ShopItem] = [
    ShopItem(
        item_id="xp_elixir",
        name="XP Elixir (2x)",
        cost=60,
        description="Doubles XP earned on your next 3 quest completions.",
        effect="+3 charges of 2x XP",
    ),
    ShopItem(
        item_id="gold_compass",
        name="Golden Compass (2x)",
        cost=50,
        description="Doubles Gold earned on your next 3 quest completions.",
        effect="+3 charges of 2x Gold",
    ),
    ShopItem(
        item_id="streak_shield",
        name="Streak Shield",
        cost=80,
        description="Automatically protects your daily streak if you miss a day.",
        effect="+1 Streak Shield",
    ),
    ShopItem(
        item_id="boss_bounty",
        name="Boss Bounty Scroll",
        cost=95,
        description="Next Hard (A) or Boss (S) quest grants +100 bonus XP.",
        effect="+1 Boss Bounty charge",
    ),
    ShopItem(
        item_id="skill_tome",
        name="Tome of Mastery",
        cost=180,
        description="Ancient manual that immediately grants +1 Skill Point.",
        effect="+1 Skill Point",
    ),
]
SHOP_MAP: dict[str, ShopItem] = {i.item_id: i for i in SHOP_ITEMS}


@dataclass(frozen=True)
class AchievementDef:
    ach_id: str
    name: str
    description: str
    xp_reward: int
    gold_reward: int


ACHIEVEMENTS: list[AchievementDef] = [
    AchievementDef("first_blood", "First Blood", "Complete your first quest.", 30, 15),
    AchievementDef("habit_starter", "Habit Forger", "Reach a 3-day streak on any daily quest.", 50, 25),
    AchievementDef("iron_will", "Iron Will", "Reach a 7-day streak on any daily quest.", 150, 75),
    AchievementDef("boss_slayer", "Boss Slayer", "Complete an S-tier Boss quest.", 100, 50),
    AchievementDef("perfect_day", "Perfect Day", "Complete every daily quest in a single day.", 100, 50),
    AchievementDef("level_5", "Rising Vanguard", "Upgrade your character to Level 5.", 0, 100),
    AchievementDef("level_10", "Master Tactician", "Upgrade your character to Level 10.", 0, 250),
    AchievementDef("quantified", "Quantified Self", "Have 5+ weight or metric entries recorded.", 60, 30),
    AchievementDef("scholar", "Dedicated Scholar", "Complete 5+ study quests (+study).", 80, 40),
    AchievementDef("polymath", "Polymath", "Reach Attribute Level 2+ in 3 different tags.", 120, 60),
]
ACH_MAP: dict[str, AchievementDef] = {a.ach_id: a for a in ACHIEVEMENTS}


THEMES: dict[str, dict[str, str]] = {
    "obsidian": {
        "name": "Obsidian",
        "min_level": "1",
        "accent": "#7aa2f7",
        "secondary": "#9ece6a",
        "warning": "#e0af68",
        "bg": "#1a1b26",
        "surface": "#24283b",
    },
    "amber": {
        "name": "Amber Terminal",
        "min_level": "2",
        "accent": "#ffb86c",
        "secondary": "#f1fa8c",
        "warning": "#ff5555",
        "bg": "#1a1510",
        "surface": "#282018",
    },
    "emerald": {
        "name": "Emerald Matrix",
        "min_level": "4",
        "accent": "#50fa7b",
        "secondary": "#8be9fd",
        "warning": "#f1fa8c",
        "bg": "#0d1a14",
        "surface": "#14291f",
    },
    "nord": {
        "name": "Nord Frost",
        "min_level": "6",
        "accent": "#88c0d0",
        "secondary": "#a3be8c",
        "warning": "#ebcb8b",
        "bg": "#2e3440",
        "surface": "#3b4252",
    },
    "cyber": {
        "name": "Cyber Neon",
        "min_level": "8",
        "accent": "#ff79c6",
        "secondary": "#8be9fd",
        "warning": "#f1fa8c",
        "bg": "#141024",
        "surface": "#211a3a",
    },
    "crimson": {
        "name": "Crimson Forge",
        "min_level": "10",
        "accent": "#f7768e",
        "secondary": "#ff9e64",
        "warning": "#e0af68",
        "bg": "#1e1216",
        "surface": "#2d1a20",
    },
    "gold": {
        "name": "Gold Sovereign",
        "min_level": "15",
        "accent": "#ffd700",
        "secondary": "#ffa500",
        "warning": "#ff6b6b",
        "bg": "#1a170c",
        "surface": "#2a2412",
    },
}


def xp_required_for_level(level: int) -> int:
    """XP required to upgrade from `level` to `level + 1`."""
    return int(round(100 * (level ** 1.35)))


def get_rank_title(level: int) -> str:
    for min_lv, title in RANKS:
        if level >= min_lv:
            return title
    return "Initiate"


def get_perk_ranks(conn=None) -> dict[str, int]:
    close = False
    if conn is None:
        conn = get_db()
        close = True
    rows = conn.execute("SELECT perk_id, rank FROM unlocked_perks").fetchall()
    if close:
        conn.close()
    return {r["perk_id"]: r["rank"] for r in rows}


def get_unlocked_achievements(conn=None) -> dict[str, str]:
    close = False
    if conn is None:
        conn = get_db()
        close = True
    rows = conn.execute("SELECT ach_id, unlocked_at FROM achievements").fetchall()
    if close:
        conn.close()
    return {r["ach_id"]: r["unlocked_at"] for r in rows}


def get_global_multiplier(level: int) -> float:
    mult = 1.0 + (level - 1) * 0.05
    if level >= 5:
        mult += 0.10
    if level >= 10:
        mult += 0.20
    if level >= 15:
        mult += 0.30
    return round(mult, 2)


def get_gold_multiplier(level: int, perks: dict[str, int]) -> float:
    mult = 1.0 + (level - 1) * 0.03 + perks.get("midas_touch", 0) * 0.15
    if level >= 4:
        mult += 0.10
    if level >= 15:
        mult += 0.25
    return round(mult, 2)


def get_today_combo(conn=None) -> tuple[int, float]:
    """Return (completions_today, combo_multiplier)."""
    close = False
    if conn is None:
        conn = get_db()
        close = True
    today_str = date.today().isoformat()
    cnt = conn.execute(
        "SELECT COUNT(*) FROM task_completions WHERE completed_date = ?", (today_str,)
    ).fetchone()[0]
    if close:
        conn.close()
    if cnt >= 6:
        return cnt, 1.50
    if cnt >= 4:
        return cnt, 1.35
    if cnt >= 2:
        return cnt, 1.20
    if cnt >= 1:
        return cnt, 1.10
    return 0, 1.00


def get_profile(conn=None) -> dict[str, Any]:
    close = False
    if conn is None:
        conn = get_db()
        close = True
    row = conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
    perks = get_perk_ranks(conn)
    combo_count, combo_mult = get_today_combo(conn)
    unlocked_achs = get_unlocked_achievements(conn)
    if close:
        conn.close()

    level = row["level"]
    xp = row["xp"]
    req = xp_required_for_level(level)
    return {
        "level": level,
        "rank": get_rank_title(level),
        "xp": xp,
        "xp_required": req,
        "can_upgrade": xp >= req,
        "total_xp": row["total_xp"],
        "gold": row["gold"],
        "total_gold": row["total_gold"],
        "daily_streak": row["daily_streak"],
        "best_daily_streak": row["best_daily_streak"],
        "streak_shields": row["streak_shields"],
        "perfect_days": row["perfect_days"],
        "last_perfect_date": row["last_perfect_date"],
        "last_active_date": row["last_active_date"],
        "active_theme": row["active_theme"],
        "skill_points": row["skill_points"],
        "xp_elixir_charges": row["xp_elixir_charges"],
        "gold_compass_charges": row["gold_compass_charges"],
        "boss_bounty_charges": row["boss_bounty_charges"],
        "multiplier": get_global_multiplier(level),
        "gold_multiplier": get_gold_multiplier(level, perks),
        "combo_count": combo_count,
        "combo_mult": combo_mult,
        "perks": perks,
        "achievements": unlocked_achs,
    }


def _update_daily_streak(conn) -> bool:
    """Update global daily streak. Returns True if a Streak Shield was consumed."""
    today = date.today()
    today_str = today.isoformat()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    row = conn.execute(
        "SELECT daily_streak, best_daily_streak, last_active_date, streak_shields FROM profile WHERE id = 1"
    ).fetchone()
    last_active = row["last_active_date"]
    streak = row["daily_streak"]
    best = row["best_daily_streak"]
    shields = row["streak_shields"]
    shield_used = False

    if last_active == today_str:
        return False
    if last_active == yesterday_str:
        streak += 1
    elif last_active and shields > 0 and streak > 0:
        # Consume a Streak Shield to preserve streak across missed days
        shields -= 1
        streak += 1
        shield_used = True
    else:
        streak = 1

    best = max(best, streak)
    conn.execute(
        """
        UPDATE profile
        SET daily_streak = ?, best_daily_streak = ?, last_active_date = ?, streak_shields = ?
        WHERE id = 1
        """,
        (streak, best, today_str, shields),
    )
    return shield_used


def check_and_unlock_achievements(conn) -> list[AchievementDef]:
    """Evaluate all achievements and grant any newly earned ones."""
    unlocked = get_unlocked_achievements(conn)
    newly: list[AchievementDef] = []

    prof = get_profile(conn)
    total_completions = conn.execute("SELECT COUNT(*) FROM task_completions").fetchone()[0]
    max_task_streak = conn.execute("SELECT COALESCE(MAX(best_streak), 0) FROM tasks").fetchone()[0]
    boss_done = conn.execute(
        """
        SELECT COUNT(*) FROM task_completions tc
        JOIN tasks t ON t.id = tc.task_id
        WHERE t.tier = 'S'
        """
    ).fetchone()[0]
    metric_count = conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]
    study_done = conn.execute(
        """
        SELECT COUNT(*) FROM task_completions tc
        JOIN tasks t ON t.id = tc.task_id
        WHERE t.tags LIKE '%study%' OR t.project = 'study'
        """
    ).fetchone()[0]
    tag_attrs = get_tag_attributes(conn)
    lv2_tags = sum(1 for a in tag_attrs if a["level"] >= 2)

    checks = {
        "first_blood": total_completions >= 1,
        "habit_starter": max_task_streak >= 3 or prof["best_daily_streak"] >= 3,
        "iron_will": max_task_streak >= 7 or prof["best_daily_streak"] >= 7,
        "boss_slayer": boss_done >= 1,
        "perfect_day": prof["perfect_days"] >= 1,
        "level_5": prof["level"] >= 5,
        "level_10": prof["level"] >= 10,
        "quantified": metric_count >= 5,
        "scholar": study_done >= 5,
        "polymath": lv2_tags >= 3,
    }

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for ach_id, passed in checks.items():
        if passed and ach_id not in unlocked:
            ach = ACH_MAP[ach_id]
            conn.execute(
                "INSERT OR IGNORE INTO achievements (ach_id, unlocked_at) VALUES (?, ?)",
                (ach_id, now_str),
            )
            if ach.xp_reward or ach.gold_reward:
                conn.execute(
                    """
                    UPDATE profile
                    SET xp = xp + ?, total_xp = total_xp + ?, gold = gold + ?, total_gold = total_gold + ?
                    WHERE id = 1
                    """,
                    (ach.xp_reward, ach.xp_reward, ach.gold_reward, ach.gold_reward),
                )
                conn.execute(
                    """
                    INSERT INTO xp_events (timestamp, source, description, xp_delta, gold_delta, tag)
                    VALUES (?, 'achievement', ?, ?, ?, '')
                    """,
                    (now_str, f"Achievement Unlocked: {ach.name}", ach.xp_reward, ach.gold_reward),
                )
            newly.append(ach)

    return newly


def award_xp(
    base_xp: int,
    source: str,
    description: str,
    base_gold: int = 0,
    tags: list[str] | None = None,
    priority: str = "M",
    tier: str = "B",
    is_daily: bool = False,
    task_streak: int = 0,
    conn=None,
) -> dict[str, Any]:
    """Calculate multiplied XP & Gold, consume active buffs, persist, and check achievements."""
    close = False
    if conn is None:
        conn = get_db()
        close = True

    shield_used = _update_daily_streak(conn)
    prof = get_profile(conn)
    perks = prof["perks"]
    level = prof["level"]

    xp_mult = prof["multiplier"]
    gold_mult = prof["gold_multiplier"]
    bonus_xp_flat = 0
    buffs_used: list[str] = []

    if source in ("task", "daily"):
        # Apply daily combo multiplier
        xp_mult *= prof["combo_mult"]
        if is_daily:
            xp_mult += perks.get("momentum", 0) * 0.10
            max_streak_bonus = 0.50 + perks.get("iron_streak", 0) * 0.10
            streak_bonus = min(max(0, task_streak - 1) * 0.05, max_streak_bonus)
            xp_mult += streak_bonus
            if level >= 3:
                today_str = date.today().isoformat()
                cnt = conn.execute(
                    """
                    SELECT COUNT(*) FROM task_completions tc
                    JOIN tasks t ON t.id = tc.task_id
                    WHERE tc.completed_date = ? AND t.is_daily = 1
                    """,
                    (today_str,),
                ).fetchone()[0]
                if cnt >= 2:
                    xp_mult += 0.25
        if priority == "H" or tier in ("A", "S"):
            xp_mult += perks.get("deep_focus", 0) * 0.15

        # Active shop buffs for quests
        if prof["xp_elixir_charges"] > 0:
            xp_mult *= 2.0
            conn.execute("UPDATE profile SET xp_elixir_charges = xp_elixir_charges - 1 WHERE id = 1")
            buffs_used.append("XP Elixir 2x")
        if prof["gold_compass_charges"] > 0 and base_gold > 0:
            gold_mult *= 2.0
            conn.execute("UPDATE profile SET gold_compass_charges = gold_compass_charges - 1 WHERE id = 1")
            buffs_used.append("Golden Compass 2x")
        if prof["boss_bounty_charges"] > 0 and tier in ("A", "S"):
            bonus_xp_flat += 100
            conn.execute("UPDATE profile SET boss_bounty_charges = boss_bounty_charges - 1 WHERE id = 1")
            buffs_used.append("Boss Bounty +100 XP")

    elif source == "metric":
        bonus_xp_flat += perks.get("quantified_self", 0) * 10
        if level >= 8:
            xp_mult *= 2.0
    elif source == "log":
        bonus_xp_flat += perks.get("chronicler", 0) * 5

    earned_xp = max(1, int(round((base_xp + bonus_xp_flat) * xp_mult)))
    earned_gold = max(0, int(round(base_gold * gold_mult))) if base_gold > 0 else 0
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn.execute(
        """
        UPDATE profile
        SET xp = xp + ?, total_xp = total_xp + ?, gold = gold + ?, total_gold = total_gold + ?
        WHERE id = 1
        """,
        (earned_xp, earned_xp, earned_gold, earned_gold),
    )

    tag_list = [t.strip().lower() for t in (tags or []) if t.strip()]
    conn.execute(
        """
        INSERT INTO xp_events (timestamp, source, description, xp_delta, gold_delta, tag)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (now_str, source, description, earned_xp, earned_gold, ",".join(tag_list)),
    )

    newly_unlocked = check_and_unlock_achievements(conn)
    conn.commit()
    updated = get_profile(conn)
    if close:
        conn.close()

    return {
        "earned": earned_xp,
        "gold_earned": earned_gold,
        "multiplier": round(xp_mult, 2),
        "buffs_used": buffs_used,
        "shield_used": shield_used,
        "achievements": newly_unlocked,
        "can_upgrade": updated["can_upgrade"],
        "xp": updated["xp"],
        "xp_required": updated["xp_required"],
        "level": updated["level"],
        "gold": updated["gold"],
    }


def grant_perfect_day_bonus(conn) -> dict[str, Any] | None:
    """If all active daily tasks are completed today and bonus not yet claimed, grant +100 XP & +50 Gold."""
    today_str = date.today().isoformat()
    row = conn.execute("SELECT last_perfect_date FROM profile WHERE id = 1").fetchone()
    if row["last_perfect_date"] == today_str:
        return None

    dailies = conn.execute(
        "SELECT id, last_completed_date FROM tasks WHERE is_daily = 1 AND status != 'deleted'"
    ).fetchall()
    if not dailies:
        return None
    if not all(d["last_completed_date"] == today_str for d in dailies):
        return None

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    xp_bonus, gold_bonus = 100, 50
    conn.execute(
        """
        UPDATE profile
        SET xp = xp + ?, total_xp = total_xp + ?,
            gold = gold + ?, total_gold = total_gold + ?,
            perfect_days = perfect_days + 1, last_perfect_date = ?
        WHERE id = 1
        """,
        (xp_bonus, xp_bonus, gold_bonus, gold_bonus, today_str),
    )
    conn.execute(
        """
        INSERT INTO xp_events (timestamp, source, description, xp_delta, gold_delta, tag)
        VALUES (?, 'perfect_day', 'PERFECT DAY! All daily quests completed', ?, ?, '')
        """,
        (now_str, xp_bonus, gold_bonus),
    )
    check_and_unlock_achievements(conn)
    return {"xp": xp_bonus, "gold": gold_bonus}


def upgrade_level() -> dict[str, Any]:
    """Spend accumulated XP to upgrade to the next level and grant escalating rewards."""
    conn = get_db()
    prof = get_profile(conn)
    level = prof["level"]
    xp = prof["xp"]
    req = prof["xp_required"]

    if xp < req:
        conn.close()
        return {
            "upgraded": False,
            "message": f"Need {req - xp} more XP to upgrade to Level {level + 1} ({xp}/{req} XP).",
            "profile": prof,
        }

    new_level = level + 1
    remaining_xp = xp - req
    sp_gain = 2 if new_level % 5 == 0 else 1
    gold_bonus = 25 * new_level
    shield_bonus = 1 if new_level in (2, 6, 12, 20) else 0

    conn.execute(
        """
        UPDATE profile
        SET level = ?, xp = ?, skill_points = skill_points + ?,
            gold = gold + ?, total_gold = total_gold + ?,
            streak_shields = streak_shields + ?
        WHERE id = 1
        """,
        (new_level, remaining_xp, sp_gain, gold_bonus, gold_bonus, shield_bonus),
    )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO xp_events (timestamp, source, description, xp_delta, gold_delta, tag)
        VALUES (?, 'upgrade', ?, 0, ?, '')
        """,
        (now_str, f"Upgraded to Level {new_level} ({get_rank_title(new_level)})", gold_bonus),
    )
    newly_unlocked = check_and_unlock_achievements(conn)
    conn.commit()
    new_prof = get_profile(conn)
    conn.close()

    unlocked_milestones = [m for m in MILESTONES if m.level == new_level]
    return {
        "upgraded": True,
        "old_level": level,
        "new_level": new_level,
        "new_rank": get_rank_title(new_level),
        "skill_points_gained": sp_gain,
        "gold_bonus": gold_bonus,
        "shield_bonus": shield_bonus,
        "new_multiplier": new_prof["multiplier"],
        "milestones": unlocked_milestones,
        "achievements": newly_unlocked,
        "profile": new_prof,
    }


def upgrade_perk(perk_id: str) -> dict[str, Any]:
    if perk_id not in PERK_MAP:
        return {"ok": False, "message": f"Unknown perk '{perk_id}'."}

    perk = PERK_MAP[perk_id]
    conn = get_db()
    prof = get_profile(conn)
    if prof["skill_points"] < 1:
        conn.close()
        return {"ok": False, "message": "No skill points available. Upgrade your level to earn more."}

    current_rank = prof["perks"].get(perk_id, 0)
    if current_rank >= perk.max_rank:
        conn.close()
        return {"ok": False, "message": f"{perk.name} is already at max rank ({perk.max_rank})."}

    new_rank = current_rank + 1
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO unlocked_perks (perk_id, rank, unlocked_at)
        VALUES (?, ?, ?)
        ON CONFLICT(perk_id) DO UPDATE SET rank = excluded.rank, unlocked_at = excluded.unlocked_at
        """,
        (perk_id, new_rank, now_str),
    )
    conn.execute("UPDATE profile SET skill_points = skill_points - 1 WHERE id = 1")
    conn.commit()
    updated = get_profile(conn)
    conn.close()
    return {
        "ok": True,
        "perk": perk.name,
        "rank": new_rank,
        "max_rank": perk.max_rank,
        "message": f"Upgraded {perk.name} to Rank {new_rank}/{perk.max_rank}.",
        "profile": updated,
    }


def buy_shop_item(item_id: str) -> dict[str, Any]:
    if item_id not in SHOP_MAP:
        return {"ok": False, "message": f"Unknown shop item '{item_id}'."}
    item = SHOP_MAP[item_id]
    conn = get_db()
    prof = get_profile(conn)
    if prof["gold"] < item.cost:
        conn.close()
        return {"ok": False, "message": f"Need {item.cost} Gold (you have {prof['gold']} Gold)."}

    col_updates = {
        "xp_elixir": "xp_elixir_charges = xp_elixir_charges + 3",
        "gold_compass": "gold_compass_charges = gold_compass_charges + 3",
        "streak_shield": "streak_shields = streak_shields + 1",
        "boss_bounty": "boss_bounty_charges = boss_bounty_charges + 1",
        "skill_tome": "skill_points = skill_points + 1",
    }
    conn.execute(
        f"UPDATE profile SET gold = gold - ?, {col_updates[item_id]} WHERE id = 1",
        (item.cost,),
    )
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO xp_events (timestamp, source, description, xp_delta, gold_delta, tag)
        VALUES (?, 'shop', ?, 0, ?, '')
        """,
        (now_str, f"Bought {item.name}", -item.cost),
    )
    conn.commit()
    updated = get_profile(conn)
    conn.close()
    return {
        "ok": True,
        "item": item.name,
        "cost": item.cost,
        "message": f"Purchased {item.name} ({item.effect})!",
        "profile": updated,
    }


def get_unlocked_themes(level: int) -> list[str]:
    return [k for k, v in THEMES.items() if level >= int(v["min_level"])]


def set_theme(theme_key: str) -> dict[str, Any]:
    if theme_key not in THEMES:
        return {"ok": False, "message": f"Unknown theme '{theme_key}'."}
    conn = get_db()
    prof = get_profile(conn)
    min_lv = int(THEMES[theme_key]["min_level"])
    if prof["level"] < min_lv:
        conn.close()
        return {"ok": False, "message": f"Theme '{THEMES[theme_key]['name']}' unlocks at Level {min_lv}."}
    conn.execute("UPDATE profile SET active_theme = ? WHERE id = 1", (theme_key,))
    conn.commit()
    conn.close()
    return {"ok": True, "theme": theme_key, "name": THEMES[theme_key]["name"]}


def get_tag_attributes(conn=None) -> list[dict[str, Any]]:
    close = False
    if conn is None:
        conn = get_db()
        close = True
    rows = conn.execute(
        "SELECT tag, xp_delta FROM xp_events WHERE tag != '' AND xp_delta > 0"
    ).fetchall()
    if close:
        conn.close()

    totals: dict[str, int] = {}
    for r in rows:
        for t in r["tag"].split(","):
            t = t.strip().lower()
            if t and t != "daily":
                totals[t] = totals.get(t, 0) + r["xp_delta"]

    attrs = []
    for tag, total_xp in sorted(totals.items(), key=lambda x: x[1], reverse=True):
        lv = 1
        rem = total_xp
        while True:
            req = 75 * lv
            if rem >= req:
                rem -= req
                lv += 1
            else:
                break
        attrs.append(
            {
                "tag": tag,
                "level": lv,
                "xp": rem,
                "xp_required": 75 * lv,
                "total_xp": total_xp,
            }
        )
    return attrs


def get_recent_xp_events(limit: int = 25) -> list[dict[str, Any]]:
    conn = get_db()
    rows = conn.execute(
        "SELECT id, timestamp, source, description, xp_delta, gold_delta, tag FROM xp_events ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
