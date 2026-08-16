"""
SQLAlchemy models — the single source of truth for data shape.

Add fields/tables here first, with an Alembic migration, before anything
downstream (repos, services, embeds) depends on the new shape. See
ARCHITECTURE.md for the narrative data model and DECISIONS.md for why
specific choices (SQLite/SQLAlchemy, no GK slot, captain behind a beta
flag, per-match Game 2 squads) were made.
"""
from __future__ import annotations

import enum
from datetime import datetime
from typing import List, Optional

from sqlalchemy import JSON, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Position(str, enum.Enum):
    DEFENDER = "defender"
    MIDFIELDER = "midfielder"
    FORWARD = "forward"
    # Goalkeeper intentionally has no squad-selection slot in Game 2 (v1) —
    # kept in the enum so player records can exist without forcing a schema
    # change if a GK slot is added later. See info.md §3.1 / DECISIONS.md.
    GOALKEEPER = "goalkeeper"


class MatchStatus(str, enum.Enum):
    SCHEDULED = "scheduled"
    LOCKED = "locked"       # kickoff has passed — predictions closed
    FINISHED = "finished"   # result + stats synced, scores computed


class Team(str, enum.Enum):
    HOME = "home"
    AWAY = "away"


class CardType(str, enum.Enum):
    YELLOW = "yellow"
    RED = "red"


class Game(str, enum.Enum):
    GAME1 = "game1"  # match & season predictions
    GAME2 = "game2"  # 5-a-side fantasy team


# ─── Guild config ─────────────────────────────────────────────────────────────

class GuildConfig(Base):
    __tablename__ = "guild_config"

    guild_id: Mapped[str] = mapped_column(primary_key=True)
    allowed_channel_ids: Mapped[List[str]] = mapped_column(JSON, default=list)
    mod_role_ids: Mapped[List[str]] = mapped_column(JSON, default=list)
    # Per-guild experimental toggles — e.g. "captain" — off unless explicitly
    # enabled. Mirrors the beta_features/is_beta_enabled pattern documented
    # in CLAUDE.md. Checked, never hardcoded true/false in calling code.
    beta_features: Mapped[List[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


# ─── Squad (mod-managed player list, per guild) ───────────────────────────────

class Player(Base):
    __tablename__ = "players"
    __table_args__ = (UniqueConstraint("guild_id", "name", name="uq_player_guild_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[str] = mapped_column(ForeignKey("guild_config.guild_id"))
    name: Mapped[str]
    position: Mapped[Position]
    active: Mapped[bool] = mapped_column(default=True)
    # Optional link to the sports-data provider's player id, for auto-stat
    # matching (get_fixture_player_stats results keyed by provider player id).
    provider_player_id: Mapped[Optional[int]] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


# ─── Matches (global — not guild-scoped; one real match, shared by every guild) ─

class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_fixture_id: Mapped[int] = mapped_column(unique=True)
    competition: Mapped[str]
    kickoff_at: Mapped[datetime]  # mod-overridable; prediction/squad lock = this value, exactly
    opponent: Mapped[str]
    is_real_madrid_home: Mapped[bool]
    status: Mapped[MatchStatus] = mapped_column(default=MatchStatus.SCHEDULED)
    final_home_score: Mapped[Optional[int]] = mapped_column(default=None)
    final_away_score: Mapped[Optional[int]] = mapped_column(default=None)
    is_manual_override: Mapped[bool] = mapped_column(default=False)  # mod corrected this match's data
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    player_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), default=None)
    team: Mapped[Team]
    minute: Mapped[int]
    is_first_goal: Mapped[bool] = mapped_column(default=False)
    is_penalty: Mapped[bool] = mapped_column(default=False)
    is_own_goal: Mapped[bool] = mapped_column(default=False)
    is_outside_box: Mapped[bool] = mapped_column(default=False)


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    player_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), default=None)
    team: Mapped[Team]
    minute: Mapped[int]
    card_type: Mapped[CardType]


class MatchPlayerStats(Base):
    """Per-player, per-match performance backing Game 2 scoring."""
    __tablename__ = "match_player_stats"
    __table_args__ = (UniqueConstraint("match_id", "player_id", name="uq_match_player"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    minutes: Mapped[int] = mapped_column(default=0)
    goals: Mapped[int] = mapped_column(default=0)
    assists: Mapped[int] = mapped_column(default=0)
    recoveries: Mapped[int] = mapped_column(default=0)
    saves: Mapped[int] = mapped_column(default=0)
    goals_conceded: Mapped[int] = mapped_column(default=0)
    penalty_missed: Mapped[bool] = mapped_column(default=False)
    penalty_saved: Mapped[bool] = mapped_column(default=False)
    player_of_the_match: Mapped[bool] = mapped_column(default=False)
    yellow_cards: Mapped[int] = mapped_column(default=0)
    red_cards: Mapped[int] = mapped_column(default=0)
    own_goals: Mapped[int] = mapped_column(default=0)


# ─── Game 1: predictions ──────────────────────────────────────────────────────

class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (UniqueConstraint("guild_id", "match_id", "user_id", name="uq_prediction"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[str] = mapped_column(ForeignKey("guild_config.guild_id"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    user_id: Mapped[str]
    predicted_home_score: Mapped[int]
    predicted_away_score: Mapped[int]
    # Ordered player ids — first entry is the "first goalscorer" pick.
    predicted_scorer_ids: Mapped[List[int]] = mapped_column(JSON, default=list)
    predicted_cards: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class SeasonPrediction(Base):
    """One-time, lockable season-long top scorer/assist picks (info.md §2.3)."""
    __tablename__ = "season_predictions"
    __table_args__ = (UniqueConstraint("guild_id", "user_id", "season", name="uq_season_prediction"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[str] = mapped_column(ForeignKey("guild_config.guild_id"))
    user_id: Mapped[str]
    season: Mapped[str]
    top_scorer_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    top_assist_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    locked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


# ─── Game 2: fantasy squads ────────────────────────────────────────────────────

class FantasySquad(Base):
    """
    Per-match squad pick (not per-season) — Game 2 runs on the same
    match-by-match cadence as Game 1 per info.md §4. 2 DEF / 2 MID / 1 FWD,
    no GK slot in v1 (info.md §3.1 / DECISIONS.md).
    """
    __tablename__ = "fantasy_squads"
    __table_args__ = (UniqueConstraint("guild_id", "match_id", "user_id", name="uq_fantasy_squad"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[str] = mapped_column(ForeignKey("guild_config.guild_id"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    user_id: Mapped[str]
    defender_one_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    defender_two_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    midfielder_one_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    midfielder_two_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    forward_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    # Beta-gated (off by default) — see GuildConfig.beta_features / DECISIONS.md.
    # Nullable, no multiplier logic anywhere unless the guild's flag is on.
    captain_player_id: Mapped[Optional[int]] = mapped_column(ForeignKey("players.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


# ─── Computed scores (read model for leaderboards/stats) ─────────────────────

class ScoreLedger(Base):
    """
    Points per user, per match, per game — always recomputed in place
    (upsert), never an accumulated running total. A mod correction to a
    Match/MatchPlayerStats row must be able to overwrite this row exactly,
    with no drift. See CLAUDE.md §Persistence conventions.
    """
    __tablename__ = "score_ledger"
    __table_args__ = (UniqueConstraint("guild_id", "user_id", "match_id", "game", name="uq_score_ledger"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[str] = mapped_column(ForeignKey("guild_config.guild_id"))
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"))
    user_id: Mapped[str]
    game: Mapped[Game]
    points: Mapped[int]
    # Per-category point breakdown for a transparent "why did I get this score"
    # embed — e.g. {"scoreline": 3, "result": 2, "goalscorer": 1, "perfect_ticket": 5}.
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
