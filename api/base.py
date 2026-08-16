"""
SportsDataProvider — the interface every service depends on instead of a
concrete API client. See ARCHITECTURE.md §External API layer and
DECISIONS.md (2026-08-16, "Sports-data API abstracted behind a provider
interface") for why. Adding a second provider means implementing this
Protocol against a new class and flipping SPORTS_DATA_PROVIDER in config —
no changes anywhere else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional, Protocol


class EventType(str, Enum):
    GOAL = "goal"
    CARD = "card"


class GoalType(str, Enum):
    NORMAL = "normal"
    PENALTY = "penalty"
    OWN_GOAL = "own_goal"


class CardColor(str, Enum):
    YELLOW = "yellow"
    RED = "red"


@dataclass
class FixtureDTO:
    provider_fixture_id: int
    competition: str
    kickoff_at: datetime
    opponent: str
    is_home: bool
    status: str  # provider's raw status string; caller maps to db.models.MatchStatus


@dataclass
class FixtureResultDTO:
    provider_fixture_id: int
    final_home_score: int
    final_away_score: int
    status: str
    is_finished: bool


@dataclass
class MatchEventDTO:
    event_type: EventType
    provider_player_id: Optional[int]
    player_name: str
    minute: int
    provider_team_id: int  # caller resolves home/away by comparing to the Match's known team ids
    goal_type: Optional[GoalType] = None
    card_color: Optional[CardColor] = None
    is_outside_box: bool = False


@dataclass
class PlayerFixtureStatsDTO:
    provider_player_id: int
    player_name: str
    minutes: int = 0
    goals: int = 0
    assists: int = 0
    yellow_cards: int = 0
    red_cards: int = 0
    saves: int = 0
    tackles_and_recoveries: int = 0
    goals_conceded: int = 0
    penalty_missed: bool = False
    penalty_saved: bool = False
    player_of_the_match: bool = False
    own_goals: int = 0


@dataclass
class ProviderStatusDTO:
    plan: str
    requests_today: int
    requests_limit_per_day: int
    active: bool


@dataclass
class FixtureEventsResult:
    events: List[MatchEventDTO] = field(default_factory=list)


class SportsDataProvider(Protocol):
    """Every method is async and returns provider-agnostic DTOs, never raw JSON."""

    async def get_upcoming_fixtures(self, team_id: int, limit: int = 15) -> List[FixtureDTO]: ...

    async def get_fixture_result(self, fixture_id: int) -> FixtureResultDTO: ...

    async def get_fixture_events(self, fixture_id: int) -> List[MatchEventDTO]: ...

    async def get_fixture_player_stats(self, fixture_id: int) -> List[PlayerFixtureStatsDTO]: ...

    async def get_status(self) -> ProviderStatusDTO: ...

    async def close(self) -> None: ...
