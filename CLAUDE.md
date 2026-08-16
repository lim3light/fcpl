# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This repository is currently a bare scaffold — no application source code exists yet. Planning is done: `info.md` has the full rules/requirements spec, `ARCHITECTURE.md` has the target technical design, `DECISIONS.md` has the reasoning behind key choices already made. Update "Project status" itself once real code lands.

## What this bot is

**FCPL** — a Discord bot running two parallel prediction games on Real Madrid matches: per-match scoreline/scorer/card predictions plus season-long bonus picks (Game 1), and a 5-a-side fantasy squad scored on real player performance (Game 2). Multi-guild, no hardcoded server/role/channel state. Full rules in `info.md`; several scoring-rule edge cases are still open (see `info.md` §8) and should be resolved before `ScoringService` is implemented.

Data comes from api-football.com under a rate-limited free tier — call discipline (one call/day for schedule, one per finished match for results) is a structural requirement, not an optimization; see `ARCHITECTURE.md` §API budget discipline.

## Stack

`requirements.txt` currently still lists `motor`/`pymongo` (copied from a prior project) — this is stale. Per `DECISIONS.md`, persistence for this project is **SQLite via async SQLAlchemy** (`aiosqlite` driver, Alembic migrations), not MongoDB. Update `requirements.txt` to reflect this in the first implementation pass (swap `motor`/`pymongo` for `sqlalchemy[asyncio]`, `aiosqlite`, `alembic`) rather than carrying the stale deps forward.

Otherwise:
- `discord.py` — Discord bot framework
- `pydantic` / `pydantic-settings` — data validation and settings management
- `python-dotenv` — loads environment variables from `.env`
- `requests` / `httpx` / `aiohttp` — HTTP clients (`httpx` for the async `ApiFootballClient`)
- OpenTelemetry is a planned optional addition once core functionality works — not a v1 dependency (see `ARCHITECTURE.md` §Observability).

## Setup

```bash
pip install -r requirements.txt
```

Secrets/config are expected in a `.env` file (gitignored, and blocked from being read by Claude Code per `.claude/settings.json`). `API_KEY` (api-football.com) and `DISCORD_TOKEN` are both expected there.

## The living doc set — keep it current, every session

This project maintains four docs continuously, not just at kickoff. **Whenever a change in this repo would make one of them wrong, update it in the same turn as the code change** — don't defer doc updates to a later cleanup pass.

| File | Update when... | Shape |
|---|---|---|
| `README.md` | User-facing behavior changes: new command, new setup step, new feature | Current-state description, no history |
| `ARCHITECTURE.md` | Layering, data model, or a major flow changes | Current-state description, no history |
| `DECISIONS.md` | A consequential technical/product decision is made or changed | **Append-only.** Never edit a past entry — add a new one that supersedes it and says so |
| `CHANGELOG.md` | Any merge-worthy change lands | Dated entries under `[Unreleased]`; roll into a versioned block at release |
| `info.md` | A rules/requirements open question gets resolved, or the product spec changes | Update the relevant section in place; move resolved items out of §8 |
| `STEPS.md` | A human setup action (portal steps, `.env` fields, invite process) changes or a milestone unlocks a new "you can now do X" step | User-facing checklist, current-state, no history |

If a task is scoped enough that it's unclear which doc(s) apply, err toward updating more rather than fewer — a stale doc is worse than a redundant note. See the `fcpl-doc-maintenance-policy` memory for the fuller policy this table summarizes.

---

## Target architecture

Layer strictly, and keep the dependency direction one-way:

```
Discord Gateway
      │
      ▼
Discord layer (views / modals / cogs)   — UI only, no business logic, no direct DB writes
      │
      ▼
Service layer                            — business rules, orchestrates DB + external APIs + Discord side-effects
      │
      ▼
DB layer (repos) / AI or other external-API layer
```

- **Discord layer** (`bot/cogs/`, `bot/views/`, `bot/modals/`): captures interactions, renders UI, calls into services. Never writes to the DB directly and never contains decision logic.
- **Service layer** (`services/`): one service per domain concern. Owns business rules and orchestrates DB + external calls + Discord side-effects (role changes, channel posts). Never imports from `bot/` — it may take Discord objects (`Guild`, `Member`) as parameters for performing actions, but it doesn't build UI.
- **DB layer** (`db/`): thin repos wrapping the async SQLAlchemy session. `db/models.py` is the single source of truth for data shape — add new fields/tables there first (plus an Alembic migration), then thread them through service → repo → embed/UI.
- **External-API layer** (`api/`): wraps whatever third-party API is in play (api-football.com here) behind a client class that takes structured data in and returns a structured, validated Pydantic model out. It never imports Discord types. Callers handle the Discord side.

Wire everything together in one place — the bot subclass's `setup_hook()` — in dependency order: DB → external clients → services → persistent views → cogs → slash-command sync.

**A caveat learned building this project's DB layer**: with an async ORM session (SQLAlchemy `AsyncSession`, here), the session is *not* safe to share across concurrent interactions the way a Motor/Mongo client is — so repos aren't bot attributes. Instead the bot stores a `session_factory`, and each command opens a short-lived session per call (`async with bot.session_factory() as session:`), constructing repos against it there. Long-lived, genuinely shareable things (an HTTP-based external API client, same as `OpenRouterClient` was) *are* still bot attributes. Don't assume "store it on the bot" is universally correct — check whether the thing being stored is safe under concurrent use first.

---

## discord.py nuances to design around from day one

1. **Persistent views need `timeout=None` and `bot.add_view()` in `setup_hook`.** Any button/select that must survive a restart has to be registered at startup with a *stable* `custom_id` string — Discord routes clicks back to your handler purely by matching that string, even across restarts, with no other context. Treat `custom_id`s as an immutable API contract once shipped. Persistent views can't close over per-instance runtime state (they're rebuilt fresh from just the interaction), so anything that needs live data does a DB lookup keyed off IDs embedded in the interaction, not off closure state.

2. **Per-object (non-persistent) views vs persistent views is a real, load-bearing split.** A view built per-thread or per-submission (e.g. a moderation-decision view holding a specific record's data) is fine to build ephemerally in memory, but it goes dead on bot restart — its buttons render but do nothing. This is an acceptable, common tradeoff (cover it with a slash-command fallback for the same action), not a bug to "fix" by trying to persist everything.

3. **Modal → Modal chaining is generally unreliable and Discord officially disallows it** for the common case (opening a modal from a *button* click after already responding). The one narrow exception: a modal's `on_submit` interaction is itself unresponded until you call something on it, so `interaction.response.send_modal(...)` from inside one modal's `on_submit` does work in practice — but don't rely on this for anything more than a single extra step, and prefer collapsing multi-step forms into one modal (Discord allows up to 5 `TextInput` components) over chaining. If you need more than 5 inputs, restructure the flow (e.g. a pre-modal ephemeral Select to branch, then one modal) instead of trying to chain further.

4. **Always define `on_error()` on every View and Modal.** Discord silently swallows interaction failures otherwise — no trace anywhere. Minimum viable handler: log with full context (user id, item), then attempt a generic ephemeral failure message, wrapped in try/except itself (see nuance 9 below — the fallback send can itself throw on a dead interaction).

5. **Guild-scoped vs global slash-command sync.** Guild sync (`tree.copy_global_to(guild) + tree.sync(guild=...)`) is near-instant; global sync can take up to an hour to propagate. Gate on a `GUILD_ID` env var during development, sync globally only for production.

6. **Privileged intents (`members`, `message_content`, `presences`) are opt-in and reviewed by Discord past ~100 servers.** Only request what you actually use — no `on_member_*`/`on_presence_update` listeners, no member-cache iteration, no `.content` reads means you don't need them, and avoiding them sidesteps the verification review entirely. If you drop `members`, `guild.get_member()` becomes a cache-only lookup that can return `None` for anyone not recently interacting — always have a `guild.fetch_member()` fallback wherever member lookups matter (role assignment, DMing, mentions).

7. **Fire-and-forget tasks (`asyncio.create_task(...)`) need a retained reference or they're GC-eligible mid-execution.** This is a real, easy-to-hit bug — not theoretical. Keep a dict/set of live tasks as an attribute on the cog/service (keyed by guild id, thread id, etc. as appropriate) so the task can't vanish silently, and it doubles as a natural re-entrancy guard (reject a second bulk operation while one is already tracked as running).

8. **Fan out independent side effects with `asyncio.gather(..., return_exceptions=True)`**, and log failures per-label rather than letting one raised exception cancel the rest. E.g. one finalization decision commonly triggers: role change, log-channel post, welcome/notice post, thread archive — none of these should block or crash the others. But do the "source of truth" write (the DB state transition) *before* the gather, synchronously and awaited — so a partial failure in the gather can't leave the record in an ambiguous state if the whole operation is retried.

9. **`interaction.response` / `interaction.followup` calls can 404 (`Unknown interaction`, error 10062) if the 3-second ack window has already elapsed** — including inside your own `on_error` fallback trying to report the *original* failure. Wrap any error-path response send in its own try/except (swallow `discord.NotFound`/`discord.HTTPException`, log at debug) so a dead interaction doesn't produce a second, noisier unhandled exception on top of the real one. `defer()` buys you up to 15 minutes but must itself run within the initial 3-second window — if any `await` (DB call, etc.) happens before your first `defer()`/`response.send_*`, that's your risk window; keep it minimal, or run independent lookups concurrently with `asyncio.gather()` to shrink it.

10. **Discord `TextInput` component limits**: max 5 per modal, label ≤45 chars, and Discord-side `min_length`/`max_length` operate on *characters*, not words — if your business validation is word-count-based, don't set a character `min_length` high enough that it could reject a short-but-valid answer before your own validation even runs.

11. **A `discord.Thread` auto-unarchives the moment any message posts into it** (including a bot's own log message) — if you archive threads on completion but still want to reference them later (mod notes, lookups), expect them to pop back into the visible channel list on any activity, and consider a debounced re-archive listener (`on_message` → check DB state → schedule a delayed re-close) rather than fighting it.

---

## Persistence conventions (SQLite / async SQLAlchemy)

This project uses SQLite via async SQLAlchemy (`aiosqlite`), not MongoDB — see `DECISIONS.md` for why. The layering discipline below is carried over from a prior Mongo-based project unchanged; only the storage mechanics differ.

- **SQLAlchemy models are the schema.** One `db/models.py` with your table models + enums. Add fields/tables there first, with an Alembic migration, before anything downstream depends on the new shape.
- **Repos are thin** — `create`, `get_*`, `update_*`-style methods that do exactly one query each, no business logic. Services call repos; repos never call services.
- **Migrate, don't hand-edit schema.** Alembic from the first schema commit — this project's data model will still be moving while `info.md` §8's open questions get resolved, so treat every schema change as a migration, not an in-place edit assumed safe because "there's no data yet."
- **Index for your actual query patterns from day one**: leaderboard/ranking queries (`ScoreLedger` aggregations), duplicate-prediction guards (unique constraint on user+match), and foreign-key lookups (match→predictions, guild→config) all want indexes from the first migration, not retrofitted later.
- **Know your TOCTOU gaps.** A read-then-write duplicate check (query for "no existing prediction" in the service layer, then write later) has a race window under concurrent writes. For low-frequency human-driven actions (one user submitting one prediction) a unique constraint on the write itself (catch the integrity error) is simpler and safer than a pre-check — prefer that over a bare read-then-write guard where the DB can enforce it directly.
- **Recompute, don't accumulate, for anything a mod override can change.** `ScoreLedger` entries must be derived fresh from current `Match`/`MatchPlayerStats` data whenever that data changes (mod correction, re-sync) — never a running total that a correction has to remember to also adjust.

## External API integration conventions (LLM or other third-party APIs)

- **One client class, structured in / structured out.** It builds the request, calls the API, parses + validates the response into a Pydantic model, and raises a clear exception (e.g. `RuntimeError` with a human-readable message) on any failure. Callers never see raw API shapes.
- **Prefer provider-enforced structured output** (e.g. JSON schema response format) over prompt-only "please return JSON" instructions, and *still* validate on receipt — range-check numeric fields, enum-check string fields, coerce unrecognized values to a safe default rather than hard-failing the whole call.
- **Fail closed to a safe fallback.** If the external call fails or returns something unparseable, the system should degrade to "a human decides" (manual review path), never to "assume success" or a default accept/approve.
- **Key rotation / retry**: round-robin across multiple API keys if you have several, retry on rate-limit/empty-response with backoff, but fail fast (no retry) on hard timeouts/connection errors — retrying those just compounds latency for no benefit.
- **Keep secrets/config swappable per deployment unit** (e.g. per-guild override of model name or API keys, falling back to an env-level default) if the bot serves multiple independent communities — but don't build this speculatively if there's only ever one deployment target.

## Logging & ops conventions

- A `get_logger(name)` helper: stdout at INFO+ (operational visibility), rotating file handler at DEBUG+ (`RotatingFileHandler`, capped size + backup count) for post-hoc debugging.
- Give the bot owner a way to read logs *without SSH* if it'll run somewhere the user can't easily shell into (e.g. owner-only slash commands that tail/filter the log file and return it as a Discord message or attachment, capped under Discord's message/attachment size limits).
- Structure log lines with enough identifiers (`user=`, `guild=`, `thread=`) to grep a specific incident out of a shared log stream later.

## Testing conventions

- `pytest` + `pytest-asyncio` (`asyncio_mode = auto` in `pytest.ini`) for async test functions with no per-test boilerplate.
- In-memory SQLite (`sqlite+aiosqlite:///:memory:`) for repo/service tests — no mocking library needed for the DB layer, since SQLite has a real in-memory mode (simpler than the `mongomock-motor` setup a Mongo-based project needs).
- `ScoringService` gets exhaustive unit tests against every row of the scoring tables in `info.md` — pure function, highest-value test surface in the project, no mocking required at all.
- Mock discord.py objects (`Guild`, `Member`, `Interaction`) by hand rather than pulling in a heavier framework; drive command/view callbacks via `.callback(...)` directly to bypass discord.py's dispatch machinery in tests.
- Mock `ApiFootballClient` responses from recorded real fixture payloads, not hand-built dicts, so schema drift in the real API gets caught by tests.
- Regression-test bugs as you fix them — a fixed ordering bug, a fixed query-filter bug, etc. each earns a small permanent test asserting the correct behavior, named after the scenario, not the ticket.

## Deployment conventions

- Multi-stage Dockerfile: builder stage installs deps, runtime stage copies only the installed packages + source, runs as a non-root user, uses `tini` as PID 1 for clean signal handling.
- `docker-compose.yml` with `env_file: .env` (never baked into the image), a named volume for persistent logs, and a lightweight healthcheck (e.g. "log file was written to recently") if there's no HTTP endpoint to probe.
- `.env` is gitignored and should be excluded from Claude Code's read access via `.claude/settings.json` permissions deny-list — secrets should never enter the conversation context.
