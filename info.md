# FCPL — Product Spec (source notes)

Raw feature/rules dump for the Real Madrid Fantasy Prediction League Discord bot, restructured for reference. This is the *rules and requirements* document — see `ARCHITECTURE.md` for how it's built, `DECISIONS.md` for why specific technical choices were made, and `CHANGELOG.md` for what's actually landed.

---

## 1. Overview

A Discord bot for predicting Real Madrid results across all competitions the club plays in that season (Champions League, La Liga, Copa del Rey, etc.). Two independent games run in parallel on the same platform:

- **Game 1 — Match & Season Predictions**: predict scorelines, scorers, cards per match, plus season-long top scorer/assist picks.
- **Game 2 — 5-a-Side Fantasy Team**: pick a small fantasy squad from Real Madrid's own roster and score based on real match performance.

Multi-guild from day one — no hardcoded server, roles, or channel IDs; every server that installs the bot configures its own setup independently.

---

## 2. Game 1 — Match & Season Predictions

### 2.1 Per-match prediction

Users predict, per Real Madrid match:
- Final scoreline
- Goalscorers for Real Madrid (matching the number of goals they predicted)
- First goalscorer
- Total cards in the match (all cards, both teams)

### 2.2 Per-match scoring

| Category | Points |
|---|---|
| Scoreline (exact) | 3 |
| Result (correct W/D/L) | 2 |
| Cards (total match cards, exact) | 1 |
| Goalscorer (each correct) | 1 |
| First goalscorer (correct) | +1 bonus |
| Perfect ticket (all of the above correct for the match) | +5 bonus |

**Resolved (2026-08-16):** Perfect Ticket = result, scoreline, goalscorers, first goalscorer, and card count *all* exactly correct for that match, simultaneously. +5 on top of whatever the individual categories already scored.

### 2.3 Season-long bonus predictions

Predicted once at the start of the season only. A lock-in command prevents changes after a mod-configured deadline (or first matchday — TBD).

| Category | Points |
|---|---|
| Top scorer (season) | up to 15 |
| Top assists (season) | up to 15 |

> **Open question:** "up to 15" implies some tiering (e.g. full 15 for exact correct pick, partial credit for close picks) rather than flat win/lose. Not specified — needs a rule before implementation.

---

## 3. Game 2 — 5-a-Side Fantasy Team

### 3.1 Squad selection

- Users pick a 5-player squad **only from Real Madrid's own roster** (mod-managed player list, grouped by position).
- Composition: **2 defenders, 2 midfielders, 1 attacker**.

**Resolved (2026-08-16):**
- **No goalkeeper slot**, for now. Squad stays 5 outfield players (2 DEF / 2 MID / 1 FWD). The GK-specific scoring rows below (saves, penalty saved, GK clean sheet) stay in the scoring table/schema for when a GK slot is added later, but are inert in v1 — no user ever has a GK pick to score against.
- **Captain mechanic is removed from default play.** Not deleted from the codebase — implemented behind a per-guild beta flag (mirroring the `beta_features`/`is_beta_enabled` pattern from the prior bot, toggled via an owner/mod debug command), off by default. When off, squad selection is exactly 5 players with no captain designation and no multiplier anywhere in scoring.

### 3.2 Scoring — General actions (all positions)

**Resolved (2026-08-16):** playing-time points (the "up to 60 min" / "60+ min" rows from the original spec) are dropped entirely — unnecessary, removed from the scoring table.

| Action | Points |
|---|---|
| Goal — Defender or Goalkeeper | 6 |
| Goal — Midfielder | 5 |
| Goal — Forward | 4 |
| Goal from outside the box | +1 extra |
| Assist | 3 |
| Every 3 ball recoveries | 1 |
| Player of the Match award | 3 |

### 3.3 Scoring — Defensive & goalkeeper actions

| Action | Points |
|---|---|
| Clean sheet (GK or Defender, must play ≥60 min) | 4 |
| Clean sheet (Midfielder) | 1 |
| Every 3 saves (GK) | 1 |
| Penalty saved (GK) | 5 |
| Penalty missed (any position) | -2 |

### 3.4 Scoring — Deductions

| Action | Points |
|---|---|
| Yellow card | -1 |
| Red card (includes the yellow-card deduction if it was an upgrade) | -3 |
| Own goal | -2 |

---

## 4. Lifecycle / Flow

1. **Schedule sync** — one API call/day fetches the month's (or next N days') Real Madrid fixtures across all competitions.
2. **Prediction window** — both games are open for a given match from schedule-sync until that match's kickoff. **Resolved (2026-08-16): the lock is exactly kickoff time** — no separate, earlier deadline for either game. Kickoff time is shown to users via Discord's native `<t:unix:F>`/`<t:unix:R>` timestamp markup, which every Discord client renders in the viewer's own local timezone automatically — no per-user timezone storage or conversion needed anywhere in the bot.
3. **Kickoff-time adjustments** — mods can adjust a match's kickoff time via command; since lock = kickoff, this directly shifts that match's prediction lock time too.
4. **Result sync** — roughly 3 hours after kickoff (or on a status check), one API call fetches final result + match stats (scorers, cards, minutes, assists, saves, recoveries, POTM, etc.) and scores are computed automatically.
5. **Manual override** — mods have a command to manually enter/correct a match's scoreline, scorers, cards, and per-player stats, for when the API gets something wrong. Entering an override triggers a recompute of that match's scores for both games.
6. **Leaderboards & stats** — separate leaderboards per game. Users can view their own current/past predictions, other users' predictions, and personal stats (predictions made, correct/wrong/perfect counts). **Resolved (2026-08-16): predictions are not hidden** — visible to other users even before lock, no need to obscure them.

---

## 5. Commands (draft surface, not final)

- `/predict score` — scoreline + goalscorer(s) + cards for an upcoming match. Player/goalscorer/card options are presented as selectable dropdowns built from the mod-managed squad list — users pick from options rather than typing free text. First scorer is implicitly the first pick in the goalscorer selection order.
- `/predict topscorer`, `/predict topassister` — season-long picks, lockable once.
- `/select5asideteam` — Game 2 squad picker (2 DEF / 2 MID / 1 FWD, from the same mod-managed squad list).
- Leaderboard commands — per game, guild-scoped.
- "View prediction" commands — own predictions (current + historical) and other users' predictions for a given match/game.
- Stats command — per-user accuracy breakdown (correct / wrong / perfect counts) per game.
- Mod configuration commands (all `/configure`-style, no hardcoded values anywhere):
  - Allowed channels (bot only usable in mod-approved channels)
  - Match kickoff time overrides
  - Squad/player list management — add/remove players per position sub-list
  - Manual score/result entry and correction
  - Anything else that would otherwise be a hardcoded constant

---

## 6. Constraints

### 6.1 Persistence

**Decided:** SQLite via async SQLAlchemy (`aiosqlite` driver) — see `DECISIONS.md` for the full rationale. No MongoDB, no external DB server, no plain JSON files (rejected — this domain is relational and leaderboard/stats queries need real aggregation).

### 6.2 External sports-data API

**Resolved (2026-08-16):** the bot must not hardcode itself to api-football.com. Every service depends on a `SportsDataProvider` interface (see `ARCHITECTURE.md`); api-football.com is the first, config-selected implementation of it, swappable without touching any service code. Docs site (`api-football.com/documentation-v3`) is Cloudflare-gated and wasn't fetchable during planning — the endpoint list below is from the stable, well-established API-FOOTBALL v3 shape and should be spot-checked against the account dashboard once implementation starts, in case anything's drifted.

- `API_KEY` already set in `.env`, read via `os.getenv("API_KEY")`.
- Free-tier request budget is limited — call discipline is a hard requirement, not an optimization: **one call/day for schedule sync, one call per finished match for results/stats.** No ad hoc calls from user-facing command paths — see `ARCHITECTURE.md` §API budget discipline.
- Response headers carry rate-limit state and should be logged/monitored:
  - `x-ratelimit-requests-limit` / `x-ratelimit-requests-remaining` — daily quota
  - `X-RateLimit-Limit` / `X-RateLimit-Remaining` — per-minute quota
- Health check: `GET /status` returns account/subscription/request-usage info — useful for a mod-facing `/debug api_status`-style command.
- Endpoints the `ApiFootballProvider` implementation needs (mapped to `SportsDataProvider` methods in `ARCHITECTURE.md`):
  - `GET /fixtures?team={id}&next={n}` — upcoming fixtures for schedule sync
  - `GET /fixtures?ids={id}` — single fixture status/result check
  - `GET /fixtures/events?fixture={id}` — goals (scorer, minute, type: normal/penalty/own-goal) and cards (player, minute, yellow/red) — feeds Game 1 scoring directly
  - `GET /fixtures/players?fixture={id}` — per-player per-fixture stats (minutes, goals, assists, cards, saves, tackles/recoveries, rating) — feeds Game 2 scoring
  - `GET /players/squads?team={id}` — optional: bootstrap/refresh the mod-managed squad list instead of fully manual entry
  - `GET /status` — quota/account health
  - Response envelope: `{"get", "parameters", "errors", "results", "paging", "response": [...]}` on every endpoint.
  - Real Madrid's `team_id` in API-FOOTBALL is `541` (user-confirmed 2026-08-16) — still a config value (`TEAM_ID` in `.env`), not a literal, in case the bot is ever pointed at a different club or provider.

### 6.3 Observability

OpenTelemetry integration is desired but exploratory/learning-driven, not a v1 blocker — see `ARCHITECTURE.md` for where it should be layered in once core functionality works.

### 6.4 Scale

Guild-wise configuration throughout; the bot must be installable on multiple independent servers with no shared or hardcoded state between them.

---

## 7. Reference data — Real Madrid squad, 2026–27 season

Seed data for bootstrapping the mod-managed squad list. Treat as a starting default, not a hardcoded constant — mods must be able to edit it per guild.

```json
{
  "manager": "José Mourinho",
  "squad": {
    "goalkeepers": ["Thibaut Courtois", "Andriy Lunin"],
    "defenders": ["Éder Militão", "Antonio Rüdiger", "Ferland Mendy", "Trent Alexander-Arnold", "Álvaro Carreras", "Raúl Asencio", "Dean Huijsen", "Ibrahima Konaté", "Marc Cucurella", "Denzel Dumfries"],
    "midfielders": ["Jude Bellingham", "Eduardo Camavinga", "Federico Valverde", "Aurélien Tchouaméni", "Arda Güler", "Bernardo Silva", "Thiago Pitarch"],
    "forwards": ["Vinícius Júnior", "Kylian Mbappé", "Rodrygo", "Brahim Díaz", "Endrick", "Yan Diomandé", "Carlos Espí"]
  },
  "transfers_in": ["Yan Diomandé", "Marc Cucurella", "Bernardo Silva", "Ibrahima Konaté", "Denzel Dumfries", "Carlos Espí"],
  "transfers_out": ["Dani Carvajal", "David Alaba", "Dani Ceballos", "Gonzalo"]
}
```

---

## 8. Open questions summary (pre-implementation)

Resolved 2026-08-16 (see inline notes above and `DECISIONS.md`): Perfect Ticket win condition, season-prediction lock timing (= kickoff, no separate deadline), Game 2 goalkeeper slot (excluded for now), captain mechanic (beta-flagged, off by default), prediction visibility (not hidden), Game 2 playing-time points (removed).

Still open — does **not** block starting implementation, but must be resolved before `ScoringService`'s season-bonus scoring path is written (the rest of the engine has no dependency on it):

- [ ] Season top scorer/assist bonus — tiering rule behind "up to 15 points." No default assumption recorded yet; needs a product call (e.g. flat 15-or-0 for an exact pick vs. proximity-based partial credit) before that one code path is implemented. Everything else in `ScoringService` can be built and tested against fully-resolved rules first.
