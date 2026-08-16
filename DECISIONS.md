# Decisions

Append-only log of consequential technical/product decisions and why they were made. Never edit or delete a past entry — if a decision changes, add a new entry that supersedes it and says so explicitly. This is the "why" doc; `ARCHITECTURE.md` is the "what/how it's built now" doc, `CHANGELOG.md` is the "what landed and when" doc.

---

## 2026-08-16 — Persistence: SQLite + async SQLAlchemy, not MongoDB or JSON files

**Context:** `info.md` explicitly punted this choice ("not sure, can I use sql locally... or something not heavy... maybe json files"). A prior bot in this user's other projects used MongoDB/Motor, but this project has no multi-server DB requirement and the user wants to avoid the operational overhead of running/maintaining an external DB.

**Decision:** SQLite as the storage engine, accessed through async SQLAlchemy 2.0 (`aiosqlite` driver), with Alembic for migrations from the first schema commit.

**Alternatives considered:**
- **MongoDB** — rejected. Explicitly what the user wants to avoid; also a poor fit here regardless — this domain (predictions, matches, players, leaderboards, per-user stats) is relational with real aggregation needs (rankings, accuracy stats), which is exactly what document stores handle worse than SQL.
- **JSON files** — rejected. Simplest to inspect by hand, but no real querying or indexing; every leaderboard/stats read means loading and scanning full files in Python, and concurrent-write safety (multiple predictions landing near-simultaneously) would have to be hand-rolled. Doesn't scale past a toy amount of data.
- **Raw `aiosqlite`, no ORM** — considered as a lighter-weight alternative to a full ORM. Rejected in favor of SQLAlchemy because the schema will actively change while the open questions in `info.md` §8 get resolved (captain mechanic, GK slot, season-bonus tiering), and hand-written migrations for that churn are more risk than an ORM + Alembic is worth carrying.

**Consequences:**
- `requirements.txt` (currently copied from the prior Mongo-based bot) needs `motor`/`pymongo` swapped for `sqlalchemy[asyncio]`, `aiosqlite`, and `alembic` — not yet done as of this entry; flagged for the first implementation pass, not done speculatively ahead of code existing.
- DB layer conventions in `CLAUDE.md` (thin repos, Pydantic-shaped inputs/outputs, one query per repo method) still apply — SQLAlchemy models replace Motor documents, repos replace Motor queries, but the layering discipline is unchanged.
- In-memory SQLite (`sqlite+aiosqlite:///:memory:`) is available for tests, which is simpler than the `mongomock-motor` setup the prior bot needed.

---

## 2026-08-16 — Adopted a living four-doc set, carried over from a prior project's conventions

**Context:** A prior discord.py bot in this user's other projects (`groundsman`) used a doc set (`ARCHITECTURE.md`, `README.md`, `CHANGELOG.md`, plus mod/dev guides) that worked well for keeping a solo-maintained bot's design legible over months of iteration. The user asked for the same discipline here, plus a `DECISIONS.md` this project didn't have before.

**Decision:** Maintain four living docs continuously, not just at project kickoff:
- `README.md` — user-facing: what it does, setup, command surface. Update when user-facing behavior changes.
- `ARCHITECTURE.md` — current-state technical design. Update when layering, data model, or major flow changes. Describes *now*, not history.
- `DECISIONS.md` — this file. Append-only ADR-style log. Add an entry whenever a consequential technical or product decision is made or changed.
- `CHANGELOG.md` — dated entries under `[Unreleased]`, rolled into a versioned block at release. Add an entry for every merge-worthy change.

**Consequences:** This is a standing process commitment, not a one-time setup task — see the project memory recorded alongside this decision for the concrete "when do I touch which file" policy Claude should follow in every future session on this repo.

---

## 2026-08-16 — Game rule resolutions (batch)

**Context:** `info.md` §8 listed six open scoring/product questions blocking precise implementation. The user resolved five of them directly; recorded here verbatim with rationale where given.

**Decisions:**
- **Perfect Ticket** = result + scoreline + goalscorers + first goalscorer + card count all exactly correct simultaneously → +5 bonus.
- **Prediction/lineup lock = kickoff time**, exactly, for both games. No separate earlier deadline. Kickoff-time mod overrides shift the lock automatically since lock is derived from it, not stored independently.
- **Kickoff time display** uses Discord's native `<t:unix:F>` / `<t:unix:R>` timestamp markup, which renders in each viewer's own client-side timezone with zero backend timezone handling. No per-user timezone field, no conversion logic — this was almost free once recognized as a Discord platform feature rather than an app-level problem.
- **No goalkeeper slot** in the Game 2 5-a-side squad, for now. GK-specific scoring rows stay in the rules/schema (dormant) for a possible future addition, not implemented against in v1.
- **Captain mechanic removed from default gameplay**, but not deleted from the codebase — implemented behind a per-guild beta flag off by default, following the `beta_features`/`is_beta_enabled` toggle pattern from the prior bot (owner/mod-only `/debug beta` command). Rationale: cheap to build once the squad-selection code exists, costs nothing while disabled, and avoids relitigating this later if the user changes their mind.
- **Predictions are not hidden** from other users before lock — no spoiler-protection mechanic needed anywhere (no ephemeral-until-lock logic, no ephemeral ->public transition to build).
- **Game 2 playing-time points removed** (the "up to 60 min" / "60+ min" rows) — judged unnecessary complexity for the value they added.

**Still open:** season-long top scorer/assist bonus tiering behind "up to 15 points max" — no default assumed, flagged in `info.md` §8, does not block starting implementation (only blocks that one `ScoringService` code path).

**Consequences:** `ScoringService`'s per-match and Game 2 rules can now be implemented and exhaustively unit-tested with no remaining ambiguity. The season-bonus path should be stubbed (raise `NotImplementedError` or return a placeholder, clearly marked) rather than guessed at, until that one question is resolved.

---

## 2026-08-16 — Sports-data API abstracted behind a provider interface, not called directly

**Context:** The user wants the sports-data source easily swappable — "in case we don't use other api it should be easily changeable" — rather than the bot being hard-wired to api-football.com specifically. This mirrors the prior bot's `OpenRouterClient` pattern, where the doc set explicitly called out "to change the AI provider, rewrite this one class — the rest of the system doesn't care."

**Decision:** Introduce a `SportsDataProvider` interface (`api/base.py`) that every service depends on — `get_upcoming_fixtures`, `get_fixture_result`, `get_fixture_events`, `get_fixture_player_stats`, `get_status`, all returning provider-agnostic Pydantic DTOs. `ApiFootballProvider` (`api/football_provider.py`) is the first, config-selected implementation (`SPORTS_DATA_PROVIDER=api_football` in `.env`). No service or command handler imports the concrete provider class directly — only the interface type, with the concrete instance built once in `setup_hook` and injected, same wiring discipline as everything else in this codebase.

**Consequences:** Adding a second provider later means writing one new class against the same interface and flipping a config value — zero changes to `ScoringService`, `ScheduleService`, `ResultService`, or any Discord-layer code. The api-football.com docs site was Cloudflare-blocked during this planning pass (403 on every fetch attempt), so the endpoint list in `info.md` §6.2 is from established API-FOOTBALL v3 knowledge, not a live fetch — worth a spot-check against the real dashboard docs before the provider implementation is trusted in production, but this doesn't block writing the interface or the DTOs, which are provider-agnostic by design.
