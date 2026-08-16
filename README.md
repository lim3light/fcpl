# FCPL — Real Madrid Fantasy Prediction League Bot

**Status: pre-implementation.** This README describes the planned product. No bot code exists in this repo yet — see `CHANGELOG.md` for what has actually landed, `info.md` for the full rules spec, and `ARCHITECTURE.md` for how it's built.

---

## What it is

A Discord bot running two parallel prediction games on Real Madrid matches, across every competition the club plays in that season:

- **Game 1 — Match & Season Predictions**: predict each match's scoreline, goalscorers, first scorer, and total cards, plus one-time season-long top scorer/assist picks. Scored per a fixed points table.
- **Game 2 — 5-a-Side Fantasy Team**: pick a small squad from Real Madrid's own roster (2 defenders, 2 midfielders, 1 attacker) and score based on real match performance (goals, assists, clean sheets, cards, etc.).

Predictions lock automatically at kickoff. Results and player stats sync automatically from a football data API a few hours after each match, with a mod override path for corrections.

Built to be installed on multiple independent Discord servers — every server configures its own channels, mod roles, kickoff overrides, and player list.

---

## Requirements (planned)

- Python 3.11+
- SQLite (bundled — no external DB server to run or maintain)
- Discord bot token
- api-football.com API key (free-tier rate limits apply — see `ARCHITECTURE.md` §API budget discipline)

## Local Setup

Not yet implemented. Will follow the standard shape once code lands:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp env.example .env
# fill in DISCORD_TOKEN, API_KEY

python main.py
```

---

## Commands (planned surface — see `info.md` §5 for the working draft)

| Command | Purpose |
|---|---|
| `/predict score` | Predict scoreline, goalscorers, cards for an upcoming match |
| `/predict topscorer` / `/predict topassister` | One-time season-long bonus picks |
| `/select5asideteam` | Pick your Game 2 fantasy squad |
| Leaderboard commands | Per-game rankings, guild-scoped |
| Stats commands | Your prediction accuracy (correct / wrong / perfect) |
| `/configure ...` (mod) | Channels, kickoff overrides, squad list, manual score entry |

---

## Project structure (planned)

Mirrors the layering in `ARCHITECTURE.md`:

```
fcpl/
├── main.py
├── config.py
├── bot/
│   ├── bot.py
│   ├── cogs/           predict_cog, team_cog, leaderboard_cog, setup_cog, debug_cog
│   └── views/           player-select dropdowns, squad picker
├── services/            PredictionService, FantasyTeamService, ScoringService,
│                        ScheduleService, ResultService, SquadService, LeaderboardService
├── db/                  SQLAlchemy models + repos, Alembic migrations
├── api/                 ApiFootballClient
├── info.md              rules & requirements spec
├── ARCHITECTURE.md      current-state technical design
├── DECISIONS.md         why things were built this way
└── CHANGELOG.md         what's actually landed
```

---

## Changelog

See `CHANGELOG.md` for a full history of changes.
