# Changelog

All notable changes to FCPL will be documented here.

**Format:** `[version] YYYY-MM-DD` for releases; **`[Unreleased]`** holds day-to-day changes until the next tag.

---

## [Unreleased]

### 2026-08-16 (implementation — scaffolding, DB layer, ScoringService)
- Project scaffolding: `requirements.txt`/`requirements-dev.txt` rewritten off Mongo (SQLAlchemy/aiosqlite/alembic, discord.py, httpx, pydantic-settings), `config.py` (`Settings` incl. `SPORTS_DATA_PROVIDER`, `TEAM_ID=541`, DB URL, sync cadence), `utils/logger.py`, `env.example`, package skeleton (`bot/`, `db/`, `services/`, `api/`, `utils/`, `tests/`).
- `.gitignore` cleaned up — dropped stale entries carried over from the prior project (`readme.txt`, `mod_guide.md`, etc.), added `*.db`/`logs/`/`.pytest_cache/`.
- DB layer: `db/models.py` — full SQLAlchemy schema (`GuildConfig`, `Player`, `Match`, `Goal`, `Card`, `MatchPlayerStats`, `Prediction`, `SeasonPrediction`, `FantasySquad`, `ScoreLedger`); `db/session.py` — async engine/session factory. Alembic initialized (async template), wired to the app's own config/models, first migration generated and applied cleanly against a real SQLite file.
- Corrected a data-model assumption from the initial `ARCHITECTURE.md` draft: `FantasySquad` is per-match, not per-season — matches the stated flow in `info.md` §4 ("players can predict for GAME 1 and GAME 2, till kickoff").
- `services/scoring.py` — `ScoringService` as pure functions (`score_prediction`, `score_fantasy_squad`; `score_season_prediction` stubbed `NotImplementedError` pending the one remaining open rule). Implements every resolved rule from `info.md` §2-3 exactly, including the multiset goalscorer-matching logic and the red-card-supersedes-yellow rule.
- `tests/test_scoring.py` — 43 tests, one (or a parametrized set) per scoring rule, including edge cases (duplicate scorer predictions, extra/missing scorer picks blocking perfect ticket, clean-sheet minute/goals-conceded gating, red/yellow non-stacking). All passing.
- Verified the full schema creates and migrates cleanly end-to-end against a real SQLite file (test artifact removed after verification).
- Real Madrid's API-FOOTBALL `team_id` confirmed as `541` by the user.
- `api/base.py` — `SportsDataProvider` Protocol + provider-agnostic DTOs (`FixtureDTO`, `FixtureResultDTO`, `MatchEventDTO`, `PlayerFixtureStatsDTO`, `ProviderStatusDTO`).
- `api/football_provider.py` — `ApiFootballProvider` implementation: fixtures, fixture result, fixture events (goals/cards, dropping unmodeled event types like substitutions), per-player fixture stats, account status/quota. Rate-limit headers logged at DEBUG. Raises `ApiFootballError` on any request/parse/error-envelope failure rather than ever returning partial or guessed data.
- `tests/test_football_provider.py` — 8 tests against representative API-FOOTBALL v3 payloads via `httpx.MockTransport`. Flagged two integration gaps for `ResultService` to handle later: own-goal events aren't in the per-player stats endpoint (must be merged in from `/fixtures/events`), and "ball recoveries" is an approximated stat (no native equivalent in the API).

### 2026-08-16 (implementation — bot skeleton, mod commands, /predict score)
- `bot/bot.py` (`FCPLBot`) + `main.py` — bot skeleton with no privileged intents. Repos are opened per-command against `bot.session_factory` rather than stored as bot attributes, since an async SQLAlchemy session isn't safely shareable across concurrent interactions the way the prior bot's Motor client was — documented as a general nuance in `CLAUDE.md`.
- `db/repos.py` — `GuildConfigRepo`, `PlayerRepo`, `MatchRepo`, `PredictionRepo`. 15 tests against a real in-memory SQLite DB.
- `bot/embeds.py` — the embed design system (palette, match-select/prediction-confirmation/squad-list/error builders).
- `services/prediction_service.py` — lock-time (= kickoff, exactly) and value validation, 5 tests.
- `bot/views/predict_views.py` + `bot/cogs/predict_cog.py` — `/predict score` end-to-end: match select → score/cards modal → first-goalscorer select → other-goalscorers select (skipped if 0 or 1 RM goals predicted). Known v1 limitation noted in `ARCHITECTURE.md`: a repeated scorer pick (hat-trick) isn't expressible in one multi-select pass.
- `bot/cogs/setup_cog.py` + `utils/permissions.py` — `/configure channels`, `/configure squad_add`/`squad_remove`/`squad_list`, `/configure match_add` (manual match entry). Owner-or-admin permission check + a channel-allowlist check (no-op until a guild configures one, so a fresh install isn't locked out of every channel).
- 67/67 tests passing; all new bot/cog/view modules smoke-import cleanly. Not yet run against a live Discord token — see `STEPS.md`.
- `STEPS.md` added — human setup checklist (Developer Portal, API key, `.env`) plus a running "what's done / what to test / what's next" status section for whoever's driving development day to day.

### 2026-08-16 (planning)
- Restructured `info.md` from raw notes into a structured spec (overview, per-game rules tables, lifecycle, command surface, constraints, open questions).
- Established `ARCHITECTURE.md`, `README.md`, `DECISIONS.md`, and this changelog as the project's living doc set (see `DECISIONS.md` for the doc-maintenance convention itself).
- Decided persistence: SQLite via async SQLAlchemy (`aiosqlite`), not MongoDB or JSON files — see `DECISIONS.md`.
- Resolved five of six `info.md` open questions (Perfect Ticket definition, prediction/lineup lock = kickoff, no GK slot in Game 2, captain mechanic moved behind a beta flag, predictions not hidden from other users) plus dropped Game 2's playing-time scoring rows — see `DECISIONS.md`. Season top-scorer/assist bonus tiering remains open.
- Designed the `SportsDataProvider` abstraction so the sports-data source isn't hard-wired to api-football.com — see `ARCHITECTURE.md` §External API layer and `DECISIONS.md`.
- Added a living build-order checklist to `ARCHITECTURE.md` §Build roadmap.
- No application code yet as of this entry — planning/spec work only.
