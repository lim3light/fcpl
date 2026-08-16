# STEPS — status, what to test, what's next

The dev-facing handoff doc: where things stand, what you can actually run right now, and what to do first. I update the **Status** section every time a meaningful chunk of work lands — check here first when picking this project back up. One-time account/portal setup (things only you can do) is further down and doesn't change often.

---

## Status (updated 2026-08-16, end of the /predict score slice)

### Done and tested
- **Rules & spec** — `info.md` fully resolved except one open question (season top-scorer/assist bonus tiering — doesn't block anything else).
- **DB layer** — full SQLAlchemy schema (`db/models.py`), Alembic migrations working, repos for guild config / squad / matches / predictions (`db/repos.py`).
- **Scoring engine** — `services/scoring.py`, every Game 1 and Game 2 rule implemented and unit-tested (43 tests). Pure functions — no Discord or DB needed to verify these.
- **Sports-data client** — `api/football_provider.py` behind a swappable `SportsDataProvider` interface, tested against representative payloads (8 tests). *Caveat: payload shapes are from known API-FOOTBALL structure, not a live-verified fetch — the docs site was Cloudflare-blocked. Worth a real-call spot check once you have an API key wired up.*
- **Bot skeleton** — `bot/bot.py`, `main.py`, no privileged intents needed.
- **Mod commands** — `/configure channels`, `/configure squad_add` / `squad_remove` / `squad_list`, `/configure match_add` (manual match entry — this is also your workaround for "add a match" before the daily auto-sync job exists).
- **`/predict score`** — full flow: pick a match → enter score/cards in a modal → pick first goalscorer → pick remaining goalscorers (skipped if 0-1 RM goals predicted). Locks exactly at kickoff. Re-submitting before lock overwrites your previous pick.
- **67/67 tests passing.**

### Built but not yet exposed as a command
Repo methods exist and are tested, but nothing calls them from Discord yet — small follow-up work, not missing design:
- Editing an existing match's kickoff time or entering a manual result (`MatchRepo.set_kickoff` / `set_result`)
- Toggling the captain beta flag (`GuildConfigRepo.set_beta_feature`)

### Not started
- `/select5asideteam` (Game 2)
- `/predict topscorer` / `topassister` (blocked on the one open rule)
- Leaderboards, stats, "view prediction" commands
- Scheduler jobs (daily fixture sync, result sync) — until this exists, `/configure match_add` is how matches get into the system, and results have to be entered manually too (once that command exists)
- Docker/deployment files

Full authoritative checklist with more detail per item: `ARCHITECTURE.md` §Build roadmap.

### What you can test right now

**Without a bot token at all:**
```bash
conda activate discord
python -m pytest -v
```

**With a real bot token** (see One-Time Setup below if you haven't done this yet):
```bash
python main.py
```
Then in your dev server:
1. `/configure squad_add` a handful of players (need at least defenders/midfielders/forwards for the scorer-select step to have options)
2. `/configure match_add` a test match a few minutes in the future (so you can test locking too)
3. `/predict score` — run through the full flow
4. Wait past your test kickoff time, try `/predict score` again on the same match → should show it's no longer in the open list; if you have the match ID, resubmitting via a still-open flow should now report "locked"

Report back anything that breaks, looks wrong, or feels off in the embed/flow — that's exactly the kind of feedback that shapes the next slice.

---

## How we're working on this

- **I don't ask permission for routine work** in this repo (edits, installs into the `discord` conda env, running tests, generating/applying local migrations) — you told me to proceed autonomously. I still flag anything genuinely destructive before doing it.
- **Every feature lands with tests in the same pass** — if you see a roadmap item checked off in `ARCHITECTURE.md`, it has passing tests backing it, not just code that looks right.
- **Four other docs stay current as I go**, so you never have to ask "wait, how does X work" — check these before asking me to re-explain:
  - `info.md` — the rules, what's resolved vs. still open
  - `ARCHITECTURE.md` — current technical design + the build roadmap checklist
  - `DECISIONS.md` — why things were built the way they were (append-only, never edited retroactively)
  - `CHANGELOG.md` — dated log of what actually landed
- **When something's genuinely your call** (a product/gameplay decision, not an engineering one), I ask rather than guess — like the season-bonus tiering question still open in `info.md` §8.
- **Environment**: conda env `discord`, not a `.venv` — `source ~/anaconda3/etc/profile.d/conda.sh && conda activate discord`.

---

## One-time setup (do this once, then mostly ignore it)

### 1. Discord Developer Portal — create the bot application

1. https://discord.com/developers/applications → **New Application** → name it (e.g. "FCPL").
2. Left sidebar → **Bot** → **Add Bot** (may already exist by default).
3. Under **Bot** → **Reset Token** → copy it. This is `DISCORD_TOKEN` — treat it like a password.
4. Leave **Privileged Gateway Intents** all **off** (Server Members, Message Content, Presence) — this bot needs none of them.

### 2. api-football.com — get an API key

1. Sign up at https://www.api-football.com (or via RapidAPI — same underlying service).
2. Free tier is rate-limited (~100 requests/day) — this is exactly why the schedule/result sync jobs are designed around one call/day + one call per finished match.
3. Copy your key. This is `API_KEY`.

### 3. Fill in `.env`

```bash
cp env.example .env
```
Fill in at minimum: `DISCORD_TOKEN`, `API_KEY`, `GUILD_ID` (your dev server's ID — Developer Mode on, right-click server icon → Copy Server ID; makes slash commands sync instantly instead of up to an hour), `OWNER_IDS` (your Discord user ID). Everything else in `env.example` has a working default, including `TEAM_ID=541` (Real Madrid, confirmed).

### 4. Install dependencies

```bash
conda activate discord
pip install -r requirements-dev.txt
```

### 5. Invite the bot to your dev server

Developer Portal → **OAuth2 → URL Generator**:
- Scopes: `bot`, `applications.commands`
- Permissions: `View Channels`, `Send Messages`, `Embed Links`, `Read Message History`, `Attach Files`
- No Administrator, no role/channel management — this bot never touches roles or channels itself.
