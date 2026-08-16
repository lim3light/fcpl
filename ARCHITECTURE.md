# FCPL — Architecture

**Status: pre-implementation.** This is the target architecture agreed so far — no code exists yet. Update this file as code lands and reality diverges from the plan; it describes current-state design, not a historical log (that's `CHANGELOG.md`) and not the reasoning behind choices (that's `DECISIONS.md`).

See `info.md` for the full rules/requirements spec this architecture serves.

---

## Overview

Discord bot running two parallel prediction games on Real Madrid matches: **Game 1** (per-match scoreline/scorer/card predictions + season-long bonus picks) and **Game 2** (5-a-side fantasy squad scored on real player performance). Multi-guild — every server configures its own channels, roles, kickoff overrides, and squad list independently; no hardcoded IDs anywhere.

---

## Layering

Same discipline as documented in `CLAUDE.md`: Discord layer → Service layer → DB/external-API layer, one-way dependencies only.

```
Discord Gateway
      │
      ▼
Discord layer (cogs / views / modals)
      │
      ▼
Service layer (business rules, orchestration)
      │
      ▼
┌─────────────────┬─────────────────────┐
│   DB layer       │  External API layer  │
│  (SQLAlchemy)    │  (api-football.com)  │
└─────────────────┴─────────────────────┘
```

### Discord layer (planned)

- `bot/cogs/predict_cog.py` — `/predict score`, `/predict topscorer`, `/predict topassister`
- `bot/cogs/team_cog.py` — `/select5asideteam`
- `bot/cogs/leaderboard_cog.py` — leaderboard + stats + "view prediction" commands
- `bot/cogs/setup_cog.py` — mod `/configure` commands (channels, kickoff overrides, squad list management)
- `bot/cogs/debug_cog.py` — owner/mod diagnostics (log access, API quota status)
- `bot/views/` — player-select components for goalscorer/card dropdowns, squad picker; ephemeral, not persistent (per-prediction state, same tradeoff as groundsman's per-thread review views)

### Service layer (planned)

- `PredictionService` — validate + persist a Game 1 prediction against the mod-managed squad list and the match's lock time
- `FantasyTeamService` — validate + persist a Game 2 squad selection (position composition, lock time)
- `ScoringService` — **pure function(s)**: `(MatchResult, Prediction) -> points`, `(MatchPlayerStats, FantasySquad) -> points`. No I/O, no Discord, no DB — takes structured data in, returns structured data out. This is the piece most worth unit-testing exhaustively against the rules table in `info.md`, independent of everything else.
- `ScheduleService` — daily fixture sync from `ApiFootballClient`, upserts `Match` rows, computes lock times (kickoff, minus any mod override)
- `ResultService` — post-match result/stat sync, triggers `ScoringService` and writes the `ScoreLedger`; also the entry point for mod manual-override recompute
- `SquadService` — mod-managed per-guild player list (add/remove per position)
- `LeaderboardService` — aggregation queries over `ScoreLedger` for rankings and per-user stats

### DB layer (planned)

SQLAlchemy 2.0 (async, `aiosqlite` driver) models + thin repos, one file per aggregate, mirroring the DB-layer conventions in `CLAUDE.md` (repos do exactly one query each; no business logic in repos). Alembic for migrations from the first schema commit — a fantasy-scoring schema will change as open questions in `info.md` get resolved, and hand-rolled `ALTER TABLE` scripts are not worth the risk.

### External API layer (planned)

**Provider-abstracted** (see `DECISIONS.md`) — no service or command ever imports a concrete provider class, only the interface.

- `api/base.py` — `SportsDataProvider` interface (a `typing.Protocol` or ABC) + provider-agnostic Pydantic DTOs:
  - `FixtureDTO` (id, competition, kickoff_at, home/away team, status)
  - `FixtureResultDTO` (id, final score, status)
  - `MatchEventDTO` (type: goal/card, player, minute, subtype: normal/penalty/own-goal, yellow/red)
  - `PlayerFixtureStatsDTO` (player, minutes, goals, assists, cards, saves, recoveries, rating)
  - `ProviderStatusDTO` (quota/account health)
  - Interface methods: `get_upcoming_fixtures(team_id, limit)`, `get_fixture_result(fixture_id)`, `get_fixture_events(fixture_id)`, `get_fixture_player_stats(fixture_id)`, `get_status()`
- `api/football_provider.py` — `ApiFootballProvider(SportsDataProvider)`, the first (and initially only) implementation, wrapping api-football.com v3 the same way `OpenRouterClient` wrapped OpenRouter in the prior bot: structured data in, validated DTOs out, no Discord awareness. Owns:
  - Call-budget discipline (see below) — this is the provider's job, not the caller's
  - Rate-limit header parsing/logging (`x-ratelimit-*`)
  - Retry policy for transient failures only (not for empty/malformed data — that surfaces as a clear exception so a scheduled job can alert rather than silently skip)
  - Endpoint mapping (see `info.md` §6.2 for the concrete endpoint list: `/fixtures`, `/fixtures/events`, `/fixtures/players`, `/status`, `players/squads` optionally)
- Selected via config: `SPORTS_DATA_PROVIDER=api_football` (env var), instantiated once in `setup_hook`, injected into `ScheduleService`/`ResultService` as the interface type. Adding a second provider later is a new class + a config flip — zero changes anywhere else.

---

## Data model (draft — will firm up once the open questions in `info.md` §8 are resolved)

- **Guild** — per-server config: allowed channel IDs, mod role IDs, timezone/display prefs
- **Match** — competition, kickoff_at (mod-overridable), home/away, status (scheduled / locked / finished), final result payload
- **Player** — squad member: name, position, guild-scoped active flag (mod add/remove)
- **Prediction** — user, match, scoreline, goalscorer picks (ordered — first pick = first scorer), card count, locked_at
- **SeasonPrediction** — user, season, top_scorer pick, top_assist pick, locked flag (one-time lock command)
- **FantasySquad** — user, season, 5 player picks tagged by required position slot (2 DEF / 2 MID / 1 FWD, no GK slot). `captain_player_id` column exists but is only read/written when the guild's `avatar_banner_analysis`-style beta flag for captains is enabled (off by default) — see `DECISIONS.md`.
- **MatchPlayerStats** — per-player, per-match performance data backing Game 2 scoring (minutes, goals, assists, cards, saves, recoveries, POTM, clean sheet), sourced from the API or mod manual override
- **ScoreLedger** — computed points per user, per match, per game — the leaderboard/stats read model. Recomputed (not appended-and-summed) whenever a mod override changes the underlying match data, so it's always a reflection of current truth, never a running total that can drift.

## Scheduler

Two scheduled jobs (`discord.ext.tasks`, following the pattern documented in `CLAUDE.md` under discord.py nuances — start them from `setup_hook`, one cog per concern):

1. **Daily schedule sync** — 1 API call/day. Upserts upcoming `Match` rows, sets lock time = kickoff (or mod override if one already exists for that fixture).
2. **Result sync** — checked periodically, fires once per match roughly 3h after its kickoff (or on a mod-triggered status check). 1 API call per finished match, idempotent — safe to retry if a run is interrupted. Writes `MatchPlayerStats`, then hands off to `ScoringService` → `ScoreLedger`.

Manual override (mod command) writes directly to `Match`/`MatchPlayerStats` and re-invokes the same `ScoringService` recompute path the scheduled job uses — one code path for "compute scores," two triggers into it (scheduled, manual).

## API budget discipline

`ApiFootballClient` is the *only* place that calls api-football.com. No command handler calls it directly — commands only ever read from the local DB, which the two scheduled jobs (plus mod manual entry) keep up to date. This makes the free-tier daily quota a solved problem structurally, not something every call site has to remember to respect.

## Multi-guild

Every mutable setting (channels, roles, kickoff overrides, squad list, lock deadlines) lives in the `Guild`/`Player` tables scoped by `guild_id` — same principle as the prior bot's `GuildConfig` pattern. No environment-variable or code-level guild-specific values.

## Observability (deferred, exploratory)

OpenTelemetry is a "once core functionality works" addition, not a blocker (see `DECISIONS.md`). When it's added: instrument the service layer and `ApiFootballClient` first (spans around scoring computation, API calls, scheduled jobs) — that's where useful signal lives. Don't instrument the full Discord dispatch tree; discord.py's own logging plus the existing file-logger convention already covers interaction-level tracing.

## Embed / UI design

All user-facing output (predictions, squads, leaderboards, match results) goes through a shared `bot/embeds.py` module of embed-builder functions — same convention as the prior bot's `_submission_embed`/`_log_embed`/etc. pattern, so visual style stays consistent instead of being reinvented ad hoc in every cog.

Discord embed constraints/guidelines to design within:
- Title ≤256 chars, description ≤4096, up to 25 fields, each field name ≤256 / value ≤1024, total embed ≤6000 chars — budget field usage accordingly (a full prediction ticket or squad card should stay well under these, but leaderboards paginate rather than cramming everyone into one embed).
- One thumbnail + one large image per embed — use thumbnail for a player/team crest, the large image slot for something worth full width (e.g. a squad "pitch" graphic), not both fighting for attention.
- Colour is the primary at-a-glance signal (win/pending/loss, or per-game identity) — pick a small fixed palette and use it consistently (e.g. gold for pending/open predictions, green for correct/won, red for incorrect, blurple for informational), not a rainbow of one-off colours per embed.
- Emoji sparingly and consistently — as category markers (⚽ goals, 🟨/🟥 cards, 🏆 leaderboard), not decoration on every line.
- Footers for metadata that matters but shouldn't compete for attention (record IDs, "as of" timestamps) — never put anything actionable only in a footer.
- Prefer Discord's native timestamp markup (`<t:unix:R>`/`<t:unix:F>`) over hand-formatted date strings anywhere a time appears — solves the timezone requirement for free (see `DECISIONS.md`) and looks more native.
- Pair every embed that offers a decision with the matching interactive components (buttons/selects) in the same message, following the prior bot's view-attached-to-embed pattern — never an embed with instructions to "type a command" when a button could do it.

## Testing strategy (planned)

Following the conventions in `CLAUDE.md`:
- `ScoringService` gets exhaustive unit tests against every row of the scoring tables in `info.md` — this is the highest-value, easiest-to-isolate test surface in the whole project.
- `pytest` + `pytest-asyncio`, in-memory SQLite (`sqlite+aiosqlite:///:memory:`) for repo/service tests — no mocking library needed for the DB layer since SQLite has a real in-memory mode, unlike the Mongo+mongomock setup the prior bot needed.
- Mock `ApiFootballProvider` responses from recorded fixtures (real API response shapes) rather than hand-built dicts, so schema drift in the real API gets caught.

---

## Build roadmap

Living checklist — check items off as they land, and update this section (not just `CHANGELOG.md`) if the order or scope of a step changes. Each step should land with its own tests before moving to the next; nothing here should be "built" without also being tested in the same pass.

- [x] 1. Spec restructure + open questions resolved (`info.md`, `DECISIONS.md`)
- [x] 2. Sports-data API researched, provider-abstraction designed (`ARCHITECTURE.md` §External API layer)
- [ ] 3. Project scaffolding — `requirements.txt` updated off Mongo, directory layout, `config.py` (`pydantic-settings`, incl. `SPORTS_DATA_PROVIDER`/team id/API key), logging util
- [ ] 4. DB layer — SQLAlchemy models for the full data model above, Alembic init + first migration, thin repos
- [ ] 5. `ScoringService` — pure functions for Game 1 (per-match + perfect ticket) and Game 2 (goal/assist/card/clean-sheet/recovery rules, GK rows dormant, captain path behind beta flag), exhaustively unit-tested against `info.md`'s tables. Season-bonus path stubbed pending the one remaining open question.
- [ ] 6. `SportsDataProvider` interface + `ApiFootballProvider` implementation, tested against recorded fixture payloads
- [ ] 7. Discord bot skeleton — `bot/bot.py`, `setup_hook` wiring, `bot/embeds.py` design-system module
- [ ] 8. Mod configuration commands — channels allow-list, kickoff overrides, squad list management, manual score entry, beta-flag toggle (captain)
- [ ] 9. Core user commands — `/predict score`, `/predict topscorer`/`topassister`, `/select5asideteam`
- [ ] 10. Scheduler jobs — daily schedule sync, result sync (+ manual-override recompute path shared with it)
- [ ] 11. Leaderboard/stats commands + "view prediction" commands
- [ ] 12. Deployment — Dockerfile, docker-compose, env.example, README setup instructions filled in for real
- [ ] 13. Resolve remaining open question (season top scorer/assist bonus tiering) and implement that `ScoringService` path
