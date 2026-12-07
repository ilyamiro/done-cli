"""Extensive Textual TUI for done-cli."""

from __future__ import annotations

from typing import Any

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Select,
    Static,
    Switch,
    TabbedContent,
    TabPane,
)

from .ai import (
    accept_recommendation,
    recommend_task_now,
    record_with_ai,
    refuse_recommendation,
)
from .logs import format_stats, format_timeline, get_logs, log_action
from .metrics import (
    get_metric_history,
    get_metric_summary,
    list_metric_names,
    log_metric,
    render_ascii_chart,
)
from .progression import (
    ACHIEVEMENTS,
    MILESTONES,
    PERKS,
    SHOP_ITEMS,
    THEMES,
    TIERS,
    buy_shop_item,
    get_profile,
    get_recent_xp_events,
    get_tag_attributes,
    get_unlocked_themes,
    set_theme,
    upgrade_level,
    upgrade_perk,
)
from .study_sync import get_study_overview
from .tasks import (
    add_task,
    complete_task,
    cycle_task_tier,
    delete_task,
    get_task,
    list_tasks,
    update_task_settings,
)


def _bar(current: int, total: int, width: int = 20) -> str:
    if total <= 0:
        return "█" * width
    ratio = max(0.0, min(1.0, current / total))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


class TaskEditModal(ModalScreen[bool]):
    """Modal editor for all gamified task settings."""

    CSS = """
    TaskEditModal {
        align: center middle;
    }
    #edit-dialog {
        width: 74;
        height: auto;
        max-height: 90%;
        border: thick $accent;
        background: $surface;
        padding: 1 2;
    }
    #edit-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    .form-row {
        height: auto;
        margin-bottom: 1;
        align-vertical: middle;
    }
    .form-label {
        width: 16;
        padding-top: 1;
    }
    .form-field {
        width: 1fr;
    }
    #edit-buttons {
        height: auto;
        margin-top: 1;
        align-horizontal: right;
    }
    #edit-buttons Button {
        margin-left: 1;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, quest_data: dict[str, Any]) -> None:
        super().__init__()
        self.quest_data = quest_data

    def compose(self) -> ComposeResult:
        t = self.quest_data
        tier_opts = [(f"{k} - {TIERS[k]['name']} ({TIERS[k]['xp']} XP / {TIERS[k]['gold']}G)", k) for k in ("D", "C", "B", "A", "S")]
        pri_opts = [("High (H)", "H"), ("Medium (M)", "M"), ("Low (L)", "L")]

        with Vertical(id="edit-dialog"):
            yield Label(f"Edit Quest #{t['id']} Settings", id="edit-title")
            with Horizontal(classes="form-row"):
                yield Label("Title:", classes="form-label")
                yield Input(value=t["title"], id="ed-title", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Quest Tier:", classes="form-label")
                yield Select(tier_opts, value=t["tier"], id="ed-tier", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Priority:", classes="form-label")
                yield Select(pri_opts, value=t["priority"], id="ed-pri", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("XP / Gold:", classes="form-label")
                yield Input(value=str(t["xp_reward"]), placeholder="XP", id="ed-xp", classes="form-field")
                yield Input(value=str(t["gold_reward"]), placeholder="Gold", id="ed-gold", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Project:", classes="form-label")
                yield Input(value=t["project"], placeholder="e.g. study, health", id="ed-project", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Tags (csv):", classes="form-label")
                yield Input(value=t["tags"], placeholder="study,maths,gym", id="ed-tags", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Due Date:", classes="form-label")
                yield Input(value=t["due_date"] or "", placeholder="YYYY-MM-DD or today", id="ed-due", classes="form-field")
            with Horizontal(classes="form-row"):
                yield Label("Everyday Quest:", classes="form-label")
                yield Switch(value=bool(t["is_daily"]), id="ed-daily")
            with Horizontal(classes="form-row"):
                yield Label("Goal / Note:", classes="form-label")
                yield Input(value=t["note"] or "", placeholder="Quest objective or study target", id="ed-note", classes="form-field")
            with Horizontal(id="edit-buttons"):
                yield Button("Cancel", variant="default", id="btn-cancel")
                yield Button("Save Settings", variant="primary", id="btn-save")

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "ed-tier" and event.value in TIERS:
            tier_cfg = TIERS[str(event.value)]
            self.query_one("#ed-xp", Input).value = str(tier_cfg["xp"])
            self.query_one("#ed-gold", Input).value = str(tier_cfg["gold"])
            self.query_one("#ed-pri", Select).value = tier_cfg["priority"]

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel":
            self.dismiss(False)
            return
        if event.button.id == "btn-save":
            title = self.query_one("#ed-title", Input).value.strip()
            tier = str(self.query_one("#ed-tier", Select).value)
            pri = str(self.query_one("#ed-pri", Select).value)
            xp_str = self.query_one("#ed-xp", Input).value.strip()
            gold_str = self.query_one("#ed-gold", Input).value.strip()
            project = self.query_one("#ed-project", Input).value.strip()
            tags = self.query_one("#ed-tags", Input).value.strip()
            due = self.query_one("#ed-due", Input).value.strip()
            is_daily = self.query_one("#ed-daily", Switch).value
            note = self.query_one("#ed-note", Input).value.strip()

            xp_val = int(xp_str) if xp_str.isdigit() else self.quest_data["xp_reward"]
            gold_val = int(gold_str) if gold_str.isdigit() else self.quest_data["gold_reward"]
            update_task_settings(
                self.quest_data["id"],
                title=title or self.quest_data["title"],
                tier=tier,
                priority=pri,
                xp_reward=xp_val,
                gold_reward=gold_val,
                project=project,
                tags=tags,
                due_date=due,
                is_daily=is_daily,
                note=note,
            )
            self.dismiss(True)


class TaskNowModal(ModalScreen[str]):
    """Modal displaying Gemini 4 Neon (Medium) single-task recommendation with Accept or Disagree + Reason."""

    CSS = """
    TaskNowModal {
        align: center middle;
    }
    #tn-dialog {
        width: 78;
        height: auto;
        max-height: 90%;
        border: thick $accent;
        background: $surface;
        padding: 1 2;
    }
    #tn-header {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    #tn-body {
        margin-bottom: 1;
    }
    #tn-reason {
        margin-bottom: 1;
    }
    #tn-buttons {
        height: auto;
        align-horizontal: right;
    }
    #tn-buttons Button {
        margin-left: 1;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, rec: dict[str, Any]) -> None:
        super().__init__()
        self.rec = rec

    def compose(self) -> ComposeResult:
        r = self.rec
        tier_info = TIERS[r["tier"]]
        tags_s = " ".join(f"+{t}" for t in r["tags"]) or "-"
        body = (
            f"[bold]{escape(r['title'])}[/]\n"
            f"Tier: [{tier_info['color']}][{r['tier']}] {tier_info['name']}[/]  |  "
            f"Est: ~{r['estimated_minutes']} min  |  +{tier_info['xp']} XP / +{tier_info['gold']}G\n"
            f"Project: {escape(r['project'] or '-')}  |  Tags: {escape(tags_s)}\n\n"
            f"[bold]Why now:[/] {escape(r['reason'])}\n"
            f"[bold]Details:[/] {escape(r['note'] or '-')}"
        )
        with Vertical(id="tn-dialog"):
            yield Label("TASK NOW  //  Gemini 4 Neon (Medium)", id="tn-header")
            yield Static(body, id="tn-body")
            yield Input(placeholder="If disagreeing, enter your reason here...", id="tn-reason")
            with Horizontal(id="tn-buttons"):
                yield Button("Cancel", id="tn-cancel")
                yield Button("Disagree & Save Note", variant="warning", id="tn-refuse")
                yield Button("Disagree & Re-roll", variant="error", id="tn-reroll")
                yield Button("Accept as Quest", variant="success", id="tn-accept")

    def action_cancel(self) -> None:
        self.dismiss("cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "tn-cancel":
            self.dismiss("cancel")
        elif bid == "tn-accept":
            accept_recommendation(self.rec)
            self.dismiss("accepted")
        elif bid in ("tn-refuse", "tn-reroll"):
            reason = self.query_one("#tn-reason", Input).value.strip()
            refuse_recommendation(self.rec, reason or "declined in TUI")
            self.dismiss("reroll" if bid == "tn-reroll" else "refused")


class RecordModal(ModalScreen[str | None]):
    """Modal to send a natural-language --record prompt to Gemini 4 Neon (Low)."""

    CSS = """
    RecordModal {
        align: center middle;
    }
    #rec-dialog {
        width: 72;
        height: auto;
        border: thick $accent;
        background: $surface;
        padding: 1 2;
    }
    #rec-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    #rec-buttons {
        height: auto;
        margin-top: 1;
        align-horizontal: right;
    }
    #rec-buttons Button {
        margin-left: 1;
    }
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(id="rec-dialog"):
            yield Label("AI RECORD  //  Gemini 4 Neon (Low)", id="rec-title")
            yield Static(
                "Describe anything to log, schedule, or track (e.g. 'meeting at 5 on Friday', 'slept 7.5h', 'went for a run').\n"
                "The AI will autonomously pick calendar, done-cli tasks/logs/metrics, or available MCP tools."
            )
            yield Input(placeholder="What should I record?", id="rec-input")
            with Horizontal(id="rec-buttons"):
                yield Button("Cancel", id="rec-cancel")
                yield Button("Record with AI", variant="primary", id="rec-submit")

    def on_mount(self) -> None:
        self.query_one("#rec-input", Input).focus()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        val = event.value.strip()
        if val:
            self.dismiss(val)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "rec-cancel":
            self.dismiss(None)
        elif event.button.id == "rec-submit":
            val = self.query_one("#rec-input", Input).value.strip()
            self.dismiss(val or None)


class DoneTUI(App):
    """Gamified Taskwarrior + Activity Logger + Metric Tracker TUI."""

    TITLE = "done-cli  //  RPG Task & Progression Hub"
    SUB_TITLE = "Quests • Levels • Study Sync • Weight & Metrics • Timeline"

    CSS = """
    Screen {
        background: #1a1b26;
        color: #c0caf5;
    }
    #hud {
        height: 4;
        padding: 0 2;
        background: #24283b;
        border-bottom: heavy #7aa2f7;
        content-align-vertical: middle;
    }
    #hud-ready {
        background: #2d2618;
        border-bottom: heavy #e0af68;
    }
    .panel-title {
        text-style: bold;
        color: #7aa2f7;
        padding: 0 1;
        margin-top: 1;
    }
    .quick-bar {
        height: 3;
        padding: 0 1;
        margin-bottom: 1;
        align-vertical: middle;
    }
    .quick-bar Input {
        width: 1fr;
    }
    .quick-bar Button {
        margin-left: 1;
    }
    #daily-table {
        height: 1fr;
        min-height: 8;
        border: round #414868;
        margin: 0 1;
    }
    #oneoff-table {
        height: 1fr;
        min-height: 6;
        border: round #414868;
        margin: 0 1;
    }
    #quest-inspector {
        height: 3;
        padding: 0 2;
        margin: 0 1;
        background: #24283b;
        border: round #414868;
        color: #a9b1d6;
        content-align-vertical: middle;
    }
    .card {
        border: round #414868;
        background: #24283b;
        padding: 1 2;
        margin: 0 1 1 1;
        height: auto;
    }
    .split-row {
        height: auto;
    }
    .half {
        width: 1fr;
        height: auto;
    }
    #perks-table, #shop-table, #metric-table {
        height: 12;
        border: round #414868;
        margin: 0 1 1 1;
    }
    #metric-table {
        height: 1fr;
        min-height: 10;
    }
    #metric-chart {
        border: round #414868;
        background: #16161e;
        padding: 1 2;
        margin: 0 1 1 1;
        height: auto;
    }
    #activity-output {
        border: round #414868;
        background: #16161e;
        padding: 1 2;
        margin: 0 1;
        height: 1fr;
    }
    #btn-upgrade {
        margin: 0 1 1 1;
        width: 100%;
    }
    """

    BINDINGS = [
        Binding("1", "switch_tab('tab-quests')", "Quests"),
        Binding("2", "switch_tab('tab-progression')", "Levels"),
        Binding("3", "switch_tab('tab-shop')", "Armory"),
        Binding("4", "switch_tab('tab-metrics')", "Metrics"),
        Binding("5", "switch_tab('tab-logs')", "Logs"),
        Binding("u", "upgrade_level", "Upgrade Lv"),
        Binding("a", "focus_add_task", "Add Quest"),
        Binding("e", "edit_selected_task", "Edit Quest"),
        Binding("]", "bump_tier_up", "Tier+"),
        Binding("[", "bump_tier_down", "Tier-"),
        Binding("d", "delete_selected_task", "Del Quest"),
        Binding("N", "task_now", "Task Now"),
        Binding("R", "ai_record", "AI Record"),
        Binding("T", "cycle_theme", "Theme"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.active_metric: str = "weight"
        self.log_mode: str = "timeline"
        self.log_days: int | None = 7
        self._daily_row_ids: list[int] = []
        self._oneoff_row_ids: list[int] = []
        self._perk_row_ids: list[str] = []
        self._shop_row_ids: list[str] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("", id="hud")
        with TabbedContent(id="tabs"):
            with TabPane("1 Quests", id="tab-quests"):
                with Horizontal(classes="quick-bar"):
                    yield Input(
                        placeholder="Add quest: Title +tag +daily project:study tier:A due:tomorrow (press Enter)",
                        id="input-add-task",
                    )
                    yield Button("Task Now [N]", id="btn-task-now", variant="success")
                    yield Button("AI Record [R]", id="btn-ai-record", variant="primary")
                    yield Button("Edit [e]", id="btn-edit-task", variant="default")
                yield Static("EVERYDAY QUESTS  (Enter: complete  |  e: edit settings  |  [ / ]: tier  |  N: AI Task Now  |  R: AI Record)", classes="panel-title")
                yield DataTable(id="daily-table", cursor_type="row")
                yield Static("QUEST BOARD  (One-off & Boss Quests)", classes="panel-title")
                yield DataTable(id="oneoff-table", cursor_type="row")
                yield Static("Select a quest to inspect its goal & settings.", id="quest-inspector")

            with TabPane("2 Progression", id="tab-progression"):
                with VerticalScroll():
                    yield Static("", id="char-card", classes="card")
                    yield Button("UPGRADE LEVEL", id="btn-upgrade", variant="warning")
                    yield Static("SKILL TREE  (Select a perk and press Enter to spend 1 Skill Point)", classes="panel-title")
                    yield DataTable(id="perks-table", cursor_type="row")
                    with Horizontal(classes="split-row"):
                        yield Static("", id="attr-card", classes="card half")
                        yield Static("", id="milestone-card", classes="card half")
                    yield Static("", id="ach-card", classes="card")

            with TabPane("3 Armory", id="tab-shop"):
                with VerticalScroll():
                    yield Static("", id="armory-card", classes="card")
                    yield Static("ITEM SHOP  (Select an item and press Enter to buy with Gold)", classes="panel-title")
                    yield DataTable(id="shop-table", cursor_type="row")
                    yield Static("", id="ledger-card", classes="card")

            with TabPane("4 Metrics", id="tab-metrics"):
                with VerticalScroll():
                    with Horizontal(classes="quick-bar"):
                        yield Input(
                            placeholder="Log weight (e.g. 75.0) or any metric (e.g. sleep 7.5) and press Enter",
                            id="input-log-metric",
                        )
                        yield Button("Switch Metric", id="btn-cycle-metric", variant="primary")
                    yield Static("", id="metric-summary", classes="card")
                    yield Static("", id="metric-chart", markup=False)
                    yield DataTable(id="metric-table", cursor_type="row")

            with TabPane("5 Activity Log", id="tab-logs"):
                with Horizontal(classes="quick-bar"):
                    yield Input(placeholder="Log an activity (done-cli style) and press Enter", id="input-log-activity")
                    yield Button("Toggle Timeline/Table", id="btn-toggle-log-mode", variant="primary")
                    yield Button("Range: 7d", id="btn-cycle-log-days", variant="default")
                with VerticalScroll(id="activity-output"):
                    yield Static("", id="log-text", markup=False)

        yield Footer()

    def on_mount(self) -> None:
        self._setup_tables()
        self.refresh_all()

    def _setup_tables(self) -> None:
        dt_daily = self.query_one("#daily-table", DataTable)
        dt_daily.add_columns("Done", "ID", "Tier", "Quest", "Project", "Tags", "Streak", "Reward")

        dt_oneoff = self.query_one("#oneoff-table", DataTable)
        dt_oneoff.add_columns("ID", "Tier", "Pri", "Quest", "Project", "Tags", "Due", "Urg", "Reward")

        dt_perks = self.query_one("#perks-table", DataTable)
        dt_perks.add_columns("Perk", "Rank", "Effect", "Description")

        dt_shop = self.query_one("#shop-table", DataTable)
        dt_shop.add_columns("Item", "Cost", "Effect", "Description")

        dt_metric = self.query_one("#metric-table", DataTable)
        dt_metric.add_columns("Date", "Time", "Value", "Delta", "BMI", "Body Fat", "Muscle", "Source / Note")

    def _apply_theme_styles(self, theme_key: str) -> None:
        t = THEMES.get(theme_key, THEMES["obsidian"])
        self.screen.styles.background = t["bg"]
        hud = self.query_one("#hud", Static)
        hud.styles.background = t["surface"]
        hud.styles.border_bottom = ("heavy", t["accent"])

    def refresh_all(self) -> None:
        prof = get_profile()
        self._apply_theme_styles(prof["active_theme"])
        self._refresh_hud(prof)
        self._refresh_quests()
        self._refresh_progression(prof)
        self._refresh_shop(prof)
        self._refresh_metrics()
        self._refresh_logs()

    def _refresh_hud(self, prof: dict[str, Any]) -> None:
        bar = _bar(prof["xp"], prof["xp_required"], width=22)
        upgrade_tag = "  [bold yellow on #443300] ★ UPGRADE READY! Press [u] ★ [/]" if prof["can_upgrade"] else ""
        buffs = []
        if prof["xp_elixir_charges"] > 0:
            buffs.append(f"2xXP:{prof['xp_elixir_charges']}")
        if prof["gold_compass_charges"] > 0:
            buffs.append(f"2xG:{prof['gold_compass_charges']}")
        if prof["boss_bounty_charges"] > 0:
            buffs.append(f"Boss+100:{prof['boss_bounty_charges']}")
        if prof["streak_shields"] > 0:
            buffs.append(f"Shield:{prof['streak_shields']}")
        buff_str = f"  |  Buffs: {', '.join(buffs)}" if buffs else ""

        study = get_study_overview()
        mocks_str = f"  |  Mocks in {study['days_to_mocks']}d" if study.get("days_to_mocks") is not None else ""

        line1 = (
            f"[bold]LV {prof['level']} {prof['rank'].upper()}[/]  "
            f"[{bar}] {prof['xp']}/{prof['xp_required']} XP{upgrade_tag}"
        )
        line2 = (
            f"Gold: [bold yellow]{prof['gold']}G[/]  |  "
            f"Streak: [bold green]{prof['daily_streak']}d[/]  |  "
            f"Combo: [bold cyan]{prof['combo_mult']:.2f}x[/] ({prof['combo_count']} today)  |  "
            f"XP Mult: [bold]{prof['multiplier']:.2f}x[/]  |  "
            f"SP: [bold magenta]{prof['skill_points']}[/]{buff_str}{mocks_str}"
        )
        self.query_one("#hud", Static).update(f"{line1}\n{line2}")

    def _refresh_quests(self) -> None:
        dt_daily = self.query_one("#daily-table", DataTable)
        dt_daily.clear()
        self._daily_row_ids = []

        dailies = list_tasks(daily_only=True)
        for t in dailies:
            done_mark = "[green]✓ DONE[/]" if t["done_today"] else "[yellow]○ TODO[/]"
            tier_color = TIERS.get(t["tier"], TIERS["B"])["color"]
            tier_label = f"[{tier_color}][{t['tier']}] {TIERS[t['tier']]['name']}[/]"
            tags = " ".join(f"+{x}" for x in t["tags"].split(",") if x)
            streak = f"{t['active_streak']}d (best {t['best_streak']})"
            reward = f"+{t['xp_reward']}XP / +{t['gold_reward']}G"
            dt_daily.add_row(done_mark, str(t["id"]), tier_label, t["title"], t["project"] or "-", tags or "-", streak, reward)
            self._daily_row_ids.append(t["id"])

        dt_oneoff = self.query_one("#oneoff-table", DataTable)
        dt_oneoff.clear()
        self._oneoff_row_ids = []

        oneoffs = list_tasks(oneoff_only=True, include_completed=False)
        for t in oneoffs:
            tier_color = TIERS.get(t["tier"], TIERS["B"])["color"]
            tier_label = f"[{tier_color}][{t['tier']}] {TIERS[t['tier']]['name']}[/]"
            tags = " ".join(f"+{x}" for x in t["tags"].split(",") if x)
            reward = f"+{t['xp_reward']}XP / +{t['gold_reward']}G"
            dt_oneoff.add_row(
                str(t["id"]),
                tier_label,
                t["priority"],
                t["title"],
                t["project"] or "-",
                tags or "-",
                t["due_date"] or "-",
                f"{t['urgency']:.1f}",
                reward,
            )
            self._oneoff_row_ids.append(t["id"])

    def _refresh_progression(self, prof: dict[str, Any]) -> None:
        next_lv = prof["level"] + 1
        next_sp = 2 if next_lv % 5 == 0 else 1
        next_gold = 25 * next_lv
        next_ms = [m for m in MILESTONES if m.level == next_lv]
        ms_preview = f"  |  Unlocks: {next_ms[0].title} ({next_ms[0].description})" if next_ms else ""
        theme_name = THEMES.get(prof["active_theme"], THEMES["obsidian"])["name"]

        char_text = (
            f"[bold]Level {prof['level']} — {prof['rank']}[/]   (Theme: {theme_name} — press [bold]T[/] to switch)\n"
            f"Progress: [{_bar(prof['xp'], prof['xp_required'], 30)}]  {prof['xp']}/{prof['xp_required']} XP  (Total XP: {prof['total_xp']})\n"
            f"Multipliers: XP {prof['multiplier']:.2f}x  |  Gold {prof['gold_multiplier']:.2f}x  |  "
            f"Daily Streak: {prof['daily_streak']}d (Best: {prof['best_daily_streak']}d)  |  Perfect Days: {prof['perfect_days']}\n"
            f"Next Upgrade (Lv {next_lv}): +{next_sp} SP, +{next_gold} Gold, +5% XP Mult{ms_preview}"
        )
        self.query_one("#char-card", Static).update(char_text)

        btn = self.query_one("#btn-upgrade", Button)
        if prof["can_upgrade"]:
            btn.label = f"★ UPGRADE TO LEVEL {next_lv} NOW! (+{next_sp} SP, +{next_gold}G) ★"
            btn.variant = "success"
            btn.disabled = False
        else:
            need = prof["xp_required"] - prof["xp"]
            btn.label = f"Upgrade to Level {next_lv} (need {need} more XP)"
            btn.variant = "default"
            btn.disabled = True

        # Skill Tree table
        dt_perks = self.query_one("#perks-table", DataTable)
        dt_perks.clear()
        self._perk_row_ids = []
        for p in PERKS:
            rk = prof["perks"].get(p.perk_id, 0)
            rk_str = f"{rk}/{p.max_rank}" if rk < p.max_rank else f"MAX ({rk})"
            dt_perks.add_row(p.name, rk_str, p.effect_per_rank, p.description)
            self._perk_row_ids.append(p.perk_id)

        # Tag attributes
        attrs = get_tag_attributes()
        if attrs:
            attr_lines = ["[bold]RPG TAG ATTRIBUTES[/]"]
            for a in attrs[:10]:
                attr_lines.append(
                    f"+{a['tag']:<12} Lv {a['level']:<2} [{_bar(a['xp'], a['xp_required'], 12)}] {a['total_xp']} XP"
                )
        else:
            attr_lines = ["[bold]RPG TAG ATTRIBUTES[/]", "Complete tagged quests (+study, +maths, +gym) to level up attributes."]
        self.query_one("#attr-card", Static).update("\n".join(attr_lines))

        # Milestones
        ms_lines = ["[bold]LEVEL MILESTONES & THEMES[/]"]
        for m in MILESTONES:
            unlocked = prof["level"] >= m.level
            mark = "[green]✓[/]" if unlocked else "[dim]🔒[/]"
            style = "" if unlocked else "[dim]"
            end = "" if unlocked else "[/]"
            ms_lines.append(f"{mark} {style}Lv {m.level:<2} {m.title}: {m.description}{end}")
        self.query_one("#milestone-card", Static).update("\n".join(ms_lines))

        # Achievements
        ach_lines = [f"[bold]ACHIEVEMENTS ({len(prof['achievements'])}/{len(ACHIEVEMENTS)})[/]"]
        for a in ACHIEVEMENTS:
            done = a.ach_id in prof["achievements"]
            mark = "[green]★[/]" if done else "[dim]○[/]"
            rew = f"+{a.xp_reward}XP +{a.gold_reward}G"
            ach_lines.append(f"{mark} {a.name:<16} — {a.description}  ({rew})")
        self.query_one("#ach-card", Static).update("\n".join(ach_lines))

    def _refresh_shop(self, prof: dict[str, Any]) -> None:
        armory_text = (
            f"[bold]GOLD TREASURY: [yellow]{prof['gold']}G[/][/]   (Total earned: {prof['total_gold']}G)\n"
            f"Active Inventory:  XP Elixir (2x): [bold]{prof['xp_elixir_charges']}[/]  |  "
            f"Golden Compass (2x): [bold]{prof['gold_compass_charges']}[/]  |  "
            f"Streak Shields: [bold]{prof['streak_shields']}[/]  |  "
            f"Boss Bounty: [bold]{prof['boss_bounty_charges']}[/]  |  "
            f"Skill Points: [bold]{prof['skill_points']}[/]"
        )
        self.query_one("#armory-card", Static).update(armory_text)

        dt_shop = self.query_one("#shop-table", DataTable)
        dt_shop.clear()
        self._shop_row_ids = []
        for item in SHOP_ITEMS:
            afford = "[green]" if prof["gold"] >= item.cost else "[red]"
            dt_shop.add_row(item.name, f"{afford}{item.cost}G[/]", item.effect, item.description)
            self._shop_row_ids.append(item.item_id)

        events = get_recent_xp_events(12)
        lines = ["[bold]RECENT XP & GOLD LEDGER[/]"]
        for ev in events:
            xp_s = f"+{ev['xp_delta']}XP" if ev["xp_delta"] > 0 else ""
            g_s = f"{ev['gold_delta']:+d}G" if ev["gold_delta"] else ""
            delta = " ".join(x for x in (xp_s, g_s) if x)
            lines.append(f"{ev['timestamp'][5:16]}  {delta:<14}  {escape(ev['description'])}")
        self.query_one("#ledger-card", Static).update("\n".join(lines))

    def _refresh_metrics(self) -> None:
        names = list_metric_names()
        if names and not any(n["name"] == self.active_metric for n in names):
            self.active_metric = names[0]["name"]

        summary = get_metric_summary(self.active_metric)
        if summary.get("count", 0) == 0:
            self.query_one("#metric-summary", Static).update(
                f"[bold]{self.active_metric.upper()}[/]: No measurements yet. Type a value above (e.g. 75.0) or import OKOK XLS."
            )
            self.query_one("#metric-chart", Static).update("No chart data yet.")
            self.query_one("#metric-table", DataTable).clear()
            return

        unit = f" {summary['unit']}" if summary["unit"] else ""
        chg = summary["total_change"]
        chg_str = f"{chg:+.1f}{unit}"
        chg30 = f"{summary['change_30d']:+.1f}{unit}" if summary["change_30d"] is not None else "n/a"
        extra = summary.get("latest_extra", {})
        extra_bits = []
        if "bmi" in extra:
            extra_bits.append(f"BMI: {extra['bmi']}")
        if "body_fat_pct" in extra:
            extra_bits.append(f"Body Fat: {extra['body_fat_pct']}%")
        if "muscle_pct" in extra:
            extra_bits.append(f"Muscle: {extra['muscle_pct']}%")
        if "metabolism" in extra:
            extra_bits.append(f"BMR: {extra['metabolism']} kcal")
        extra_line = ("\nLatest Composition: " + "  |  ".join(extra_bits)) if extra_bits else ""

        avail = ", ".join(f"{n['name']}({n['count']})" for n in names)
        self.query_one("#metric-summary", Static).update(
            f"[bold]{self.active_metric.upper()}[/] ({summary['count']} entries)   [dim]Tracked: {avail}[/]\n"
            f"Latest: [bold]{summary['latest']:.1f}{unit}[/] ({summary['latest_ts'][:10]})  |  "
            f"Total Change: [bold]{chg_str}[/]  |  30d: {chg30}  |  "
            f"Min: {summary['min']:.1f}{unit}  |  Max: {summary['max']:.1f}{unit}  |  Avg: {summary['avg']:.1f}{unit}"
            f"{extra_line}"
        )

        history = get_metric_history(self.active_metric)
        self.query_one("#metric-chart", Static).update(
            render_ascii_chart(history, width=68, height=9, unit=summary["unit"])
        )

        dt = self.query_one("#metric-table", DataTable)
        dt.clear()
        for h in reversed(history):
            ex = h["extra"]
            d_str = f"{h['delta']:+.1f}" if h["delta"] is not None else "-"
            dt.add_row(
                h["timestamp"][:10],
                h["timestamp"][11:16],
                f"{h['value']:.1f}{unit}",
                d_str,
                str(ex.get("bmi", "-")),
                f"{ex['body_fat_pct']}%" if "body_fat_pct" in ex else "-",
                f"{ex['muscle_pct']}%" if "muscle_pct" in ex else "-",
                h["note"] or h["source"],
            )

    def _refresh_logs(self) -> None:
        rows = get_logs(days=self.log_days)
        text = format_timeline(rows) if self.log_mode == "timeline" else format_stats(rows)
        self.query_one("#log-text", Static).update(text)
        btn = self.query_one("#btn-cycle-log-days", Button)
        btn.label = f"Range: {self.log_days}d" if self.log_days else "Range: All"

    def _get_selected_task_id(self) -> int | None:
        focused = self.focused
        if isinstance(focused, DataTable):
            if focused.id == "daily-table" and self._daily_row_ids and 0 <= focused.cursor_row < len(self._daily_row_ids):
                return self._daily_row_ids[focused.cursor_row]
            if focused.id == "oneoff-table" and self._oneoff_row_ids and 0 <= focused.cursor_row < len(self._oneoff_row_ids):
                return self._oneoff_row_ids[focused.cursor_row]
        # Fallback to daily table if anything is selected
        dt_daily = self.query_one("#daily-table", DataTable)
        if self._daily_row_ids and 0 <= dt_daily.cursor_row < len(self._daily_row_ids):
            return self._daily_row_ids[dt_daily.cursor_row]
        return None

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        task_id = None
        if event.data_table.id == "daily-table" and 0 <= event.cursor_row < len(self._daily_row_ids):
            task_id = self._daily_row_ids[event.cursor_row]
        elif event.data_table.id == "oneoff-table" and 0 <= event.cursor_row < len(self._oneoff_row_ids):
            task_id = self._oneoff_row_ids[event.cursor_row]
        if task_id is not None:
            t = get_task(task_id)
            if t:
                note = t["note"] or "No extra goal note. Press e to customize tier, XP, Gold, tags, and note."
                self.query_one("#quest-inspector", Static).update(
                    f"[bold]#{t['id']} ({t['tier']})[/] {escape(t['title'])}  —  {escape(note)}"
                )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        tid = event.data_table.id
        if tid in ("daily-table", "oneoff-table"):
            row_ids = self._daily_row_ids if tid == "daily-table" else self._oneoff_row_ids
            if 0 <= event.cursor_row < len(row_ids):
                res = complete_task(row_ids[event.cursor_row])
                if res["ok"]:
                    xp = res["xp"]
                    msg = f"Completed '{res['title']}'! +{xp['earned']} XP, +{xp['gold_earned']}G"
                    if xp.get("buffs_used"):
                        msg += f" ({', '.join(xp['buffs_used'])})"
                    if res.get("perfect_day"):
                        msg += " | PERFECT DAY +100XP +50G!"
                    if xp["can_upgrade"]:
                        msg += " | LEVEL UPGRADE READY [u]!"
                    self.notify(msg, severity="information")
                    for ach in xp.get("achievements", []):
                        self.notify(f"Achievement Unlocked: {ach.name} (+{ach.xp_reward}XP, +{ach.gold_reward}G)!", severity="information")
                    self.refresh_all()
                else:
                    self.notify(res["message"], severity="warning")
        elif tid == "perks-table":
            if 0 <= event.cursor_row < len(self._perk_row_ids):
                res = upgrade_perk(self._perk_row_ids[event.cursor_row])
                self.notify(res["message"], severity="information" if res["ok"] else "warning")
                self.refresh_all()
        elif tid == "shop-table":
            if 0 <= event.cursor_row < len(self._shop_row_ids):
                res = buy_shop_item(self._shop_row_ids[event.cursor_row])
                self.notify(res["message"], severity="information" if res["ok"] else "warning")
                self.refresh_all()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        val = event.value.strip()
        if not val:
            return
        if event.input.id == "input-add-task":
            try:
                t = add_task(val)
                event.input.value = ""
                kind = "Daily Quest" if t["is_daily"] else "Quest"
                self.notify(f"Added {kind} #{t['id']} [{t['tier']}]: {t['title']}")
                self.refresh_all()
            except ValueError as exc:
                self.notify(str(exc), severity="error")
        elif event.input.id == "input-log-metric":
            parts = val.split()
            try:
                if len(parts) == 1:
                    m_name = self.active_metric
                    m_val = float(parts[0].replace(",", "."))
                    m_note = ""
                else:
                    try:
                        m_val = float(parts[0].replace(",", "."))
                        m_name = self.active_metric
                        m_note = " ".join(parts[1:])
                    except ValueError:
                        m_name = parts[0].lower()
                        m_val = float(parts[1].replace(",", "."))
                        m_note = " ".join(parts[2:])
                res = log_metric(m_name, m_val, note=m_note)
                self.active_metric = m_name
                event.input.value = ""
                xp = res["xp"]
                delta_s = f" ({res['delta']:+.1f})" if res["delta"] is not None else ""
                self.notify(f"Logged {m_name}: {m_val:g}{res['unit']}{delta_s}  |  +{xp['earned']}XP +{xp['gold_earned']}G")
                self.refresh_all()
            except ValueError:
                self.notify("Enter a number (e.g. 75.0) or 'metric value' (e.g. sleep 7.5).", severity="error")
        elif event.input.id == "input-log-activity":
            res = log_action(val)
            event.input.value = ""
            xp = res["xp"]
            self.notify(f"Logged activity! +{xp['earned']}XP")
            self.refresh_all()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-upgrade":
            self.action_upgrade_level()
        elif bid == "btn-task-now":
            self.action_task_now()
        elif bid == "btn-ai-record":
            self.action_ai_record()
        elif bid == "btn-edit-task":
            self.action_edit_selected_task()
        elif bid == "btn-cycle-metric":
            names = [n["name"] for n in list_metric_names()]
            if names:
                idx = names.index(self.active_metric) if self.active_metric in names else -1
                self.active_metric = names[(idx + 1) % len(names)]
                self._refresh_metrics()
        elif bid == "btn-toggle-log-mode":
            self.log_mode = "stats" if self.log_mode == "timeline" else "timeline"
            self._refresh_logs()
        elif bid == "btn-cycle-log-days":
            cycle = [7, 30, None]
            idx = cycle.index(self.log_days) if self.log_days in cycle else 0
            self.log_days = cycle[(idx + 1) % len(cycle)]
            self._refresh_logs()

    def action_switch_tab(self, tab_id: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab_id

    def action_focus_add_task(self) -> None:
        self.query_one("#tabs", TabbedContent).active = "tab-quests"
        self.query_one("#input-add-task", Input).focus()

    def action_upgrade_level(self) -> None:
        res = upgrade_level()
        if res["upgraded"]:
            ms_str = ""
            if res["milestones"]:
                ms_str = " | Unlocked: " + ", ".join(m.title for m in res["milestones"])
            self.notify(
                f"LEVEL UP! Now Level {res['new_level']} ({res['new_rank']})! "
                f"+{res['skill_points_gained']} SP, +{res['gold_bonus']}G, {res['new_multiplier']:.2f}x XP{ms_str}",
                severity="information",
            )
            self.refresh_all()
        else:
            self.notify(res["message"], severity="warning")

    def action_edit_selected_task(self) -> None:
        task_id = self._get_selected_task_id()
        if task_id is None:
            self.notify("Select a quest row first.", severity="warning")
            return
        task = get_task(task_id)
        if not task:
            return

        def _after_edit(saved: bool | None) -> None:
            if saved:
                self.notify(f"Saved settings for Quest #{task_id}.")
                self.refresh_all()

        self.push_screen(TaskEditModal(task), _after_edit)

    def action_bump_tier_up(self) -> None:
        task_id = self._get_selected_task_id()
        if task_id is not None:
            t = cycle_task_tier(task_id, step=1)
            if t:
                self.notify(f"Quest #{task_id} -> Tier {t['tier']} ({TIERS[t['tier']]['name']}, {t['xp_reward']}XP / {t['gold_reward']}G)")
                self.refresh_all()

    def action_bump_tier_down(self) -> None:
        task_id = self._get_selected_task_id()
        if task_id is not None:
            t = cycle_task_tier(task_id, step=-1)
            if t:
                self.notify(f"Quest #{task_id} -> Tier {t['tier']} ({TIERS[t['tier']]['name']}, {t['xp_reward']}XP / {t['gold_reward']}G)")
                self.refresh_all()

    def action_delete_selected_task(self) -> None:
        task_id = self._get_selected_task_id()
        if task_id is not None and delete_task(task_id):
            self.notify(f"Deleted Quest #{task_id}.", severity="warning")
            self.refresh_all()

    def action_task_now(self) -> None:
        self.notify("Asking Gemini 4 Neon (Medium) for your single best task right now...", severity="information")

        def _worker() -> None:
            try:
                rec = recommend_task_now()
            except Exception as exc:
                self.call_from_thread(self.notify, f"Task Now failed: {exc}", severity="error")
                return

            def _show() -> None:
                def _after(result: str | None) -> None:
                    if result == "accepted":
                        self.notify(f"Added Quest: {rec['title']}", severity="information")
                        self.refresh_all()
                    elif result == "refused":
                        self.notify("Saved refusal note for next time.", severity="warning")
                    elif result == "reroll":
                        self.notify("Saved refusal note — asking AI for another task...", severity="information")
                        self.action_task_now()

                self.push_screen(TaskNowModal(rec), _after)

            self.call_from_thread(_show)

        self.run_worker(_worker, thread=True, exclusive=True)

    def action_ai_record(self) -> None:
        def _after_prompt(text: str | None) -> None:
            if not text:
                return
            self.notify("Recording with Gemini 4 Neon (Low)...", severity="information")

            def _worker() -> None:
                try:
                    reply = record_with_ai(text)
                except Exception as exc:
                    self.call_from_thread(self.notify, f"AI Record failed: {exc}", severity="error")
                    return

                def _done() -> None:
                    self.notify(reply[:220] or "Recorded!", severity="information")
                    self.refresh_all()

                self.call_from_thread(_done)

            self.run_worker(_worker, thread=True)

        self.push_screen(RecordModal(), _after_prompt)

    def action_cycle_theme(self) -> None:
        prof = get_profile()
        unlocked = get_unlocked_themes(prof["level"])
        if len(unlocked) <= 1:
            self.notify("Reach Level 2 to unlock your next TUI theme (Amber Terminal)!", severity="warning")
            return
        idx = unlocked.index(prof["active_theme"]) if prof["active_theme"] in unlocked else 0
        nxt = unlocked[(idx + 1) % len(unlocked)]
        res = set_theme(nxt)
        if res["ok"]:
            self.notify(f"Theme switched to {res['name']}.")
            self.refresh_all()


def run_tui() -> None:
    app = DoneTUI()
    app.run()
