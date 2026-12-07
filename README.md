# done-cli

Gamified activity logger, Taskwarrior-style quest manager, metric tracker (with OKOK `.xls` import), headless Antigravity AI advisor (`--task-now` & `--record`), and Textual TUI.

## Quick start

```bash
done-cli                                         # Launch the interactive TUI
done-cli --task-now                              # Ask Gemini 4 Neon (Medium) for ONE task to do right now
done-cli --record "appointment at 5 on Friday"   # Let Gemini 4 Neon (Low) autonomously log/schedule/record it
done-cli "finished lab report"                   # Quick activity log (+XP)
done-cli --stats / --timeline                    # Classic table & 24h timeline views
```

## AI advisor & autonomous recorder

- `done-cli --task-now [prompt]`: Opens a live interactive `agy -i` session (`gemini-4-neon-medium`) pre-prompted with your `done-cli` logs, tasks, metrics, optional study plan, refusal notes, and MCP context to recommend **one** concrete task to do right now—with full conversation preservation and live steering. Inside the TUI (`N`), it suspends the TUI into the live `agy` session and resumes cleanly when you exit. Use `--task-now --auto` for headless auto-accept, or `--advisor-notes` to inspect saved notes.
- `done-cli --record [prompt]`: Opens a live interactive `agy -i` session (`gemini-4-neon-low`) attached to your terminal with your prompt pre-submitted, all `done-cli` commands and loaded MCP tools ready, no timeout, full conversation preservation, and live steering. Inside the TUI (`R`), it suspends the TUI into the live `agy` session and resumes cleanly when you exit.
- Optional local configuration (kept outside git in `~/.local/share/done/`):
  - `~/.local/share/done/config.json`: `{"mcp_workdir": "~/path/to/mcp-workspace", "study_dir": "~/path/to/study", "memory_dir": "~/.local/share/done/memory"}`
  - `~/.local/share/done/ai_context.md`: Personal rules, habit cadences, and MCP hints injected into `--task-now` and `--record`.
  - `~/.local/share/done/memory/*.md`: Optional personal memory markdown files automatically loaded into AI prompts (kept outside git).

## Quests, daily habits & progression

```bash
done-cli --add "Read 30 pages +study +daily tier:A due:tomorrow"
done-cli --tasks                                 # List your pending quests and daily habits
done-cli --done 1                                # Complete quest #1 (+XP, +Gold, streak)
done-cli --edit-task 1 --tier S --xp 150         # Customize gamified task settings
done-cli --profile                               # View level, XP, Gold, perks, and shop
done-cli --upgrade                               # Upgrade level when XP bar is full
done-cli --perk momentum                         # Spend a Skill Point on a perk
done-cli --buy xp_elixir                         # Buy buffs in the Armory with Gold
```

## Habits (quitting & building)

Track "free from X" quit streaks (with slip logging, best-run tracking, and milestones) alongside daily habits you are building:

```bash
done-cli --quit "Doomscrolling"                  # Start a 'free from X' quit counter
done-cli --build "Morning stretch"               # Start a new habit to build daily
done-cli --habits                                # View live streaks, best runs, and next milestones
done-cli --checkin 1                             # Log today's check-in (+XP, +Gold)
done-cli --slip 1 --note "late night boredom"    # Log a slip (saves run length, restarts clock)
done-cli --habit-history 1                       # View full start/slip/check-in history
done-cli --rm-habit 1                            # Delete a tracked habit
```

## Weight & metric tracking

```bash
done-cli --weight 75.0                           # Log weight in kg (+delta, +XP, +Gold)
done-cli --weight-history                        # Weight history & terminal trend chart
done-cli --metric sleep 7.5 --unit h             # Log any custom metric
done-cli --history sleep                         # History & chart for any metric
done-cli --import-okok ~/Downloads/okok-*.xls    # Import OKOK scale .xls history
```

## TUI keybindings

- `1`–`5`: Switch between Quests, Progression, Armory, Metrics, and Activity Log
- `Enter`: Complete quest / upgrade perk / buy shop item
- `N`: Run AI Task Now (`gemini-4-neon-medium`)
- `R`: Open AI Record modal (`gemini-4-neon-low`)
- `a`: Focus quick-add quest input
- `e`: Open gamified Quest Settings modal (Tier, Priority, XP, Gold, Daily toggle, Tags, Note)
- `]` / `[`: Bump selected quest Tier up/down (`D` ↔ `S`)
- `d`: Delete selected quest
- `u`: Upgrade character level
- `T`: Cycle unlocked TUI themes
- `q`: Quit
