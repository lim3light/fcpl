# Changelog

All notable changes to FCPL will be documented here.

**Format:** `[version] YYYY-MM-DD` for releases; **`[Unreleased]`** holds day-to-day changes until the next tag.

---

## [Unreleased]

### 2026-08-16
- Restructured `info.md` from raw notes into a structured spec (overview, per-game rules tables, lifecycle, command surface, constraints, open questions).
- Established `ARCHITECTURE.md`, `README.md`, `DECISIONS.md`, and this changelog as the project's living doc set (see `DECISIONS.md` for the doc-maintenance convention itself).
- Decided persistence: SQLite via async SQLAlchemy (`aiosqlite`), not MongoDB or JSON files — see `DECISIONS.md`.
- Resolved five of six `info.md` open questions (Perfect Ticket definition, prediction/lineup lock = kickoff, no GK slot in Game 2, captain mechanic moved behind a beta flag, predictions not hidden from other users) plus dropped Game 2's playing-time scoring rows — see `DECISIONS.md`. Season top-scorer/assist bonus tiering remains open.
- Designed the `SportsDataProvider` abstraction so the sports-data source isn't hard-wired to api-football.com — see `ARCHITECTURE.md` §External API layer and `DECISIONS.md`.
- Added a living build-order checklist to `ARCHITECTURE.md` §Build roadmap.
- No application code yet as of this entry — planning/spec work only.
