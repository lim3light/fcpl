"""
ApiFootballProvider — the first (and initially only) SportsDataProvider
implementation, wrapping api-football.com v3. See ARCHITECTURE.md §External
API layer and info.md §6.2 for the endpoint list and DECISIONS.md for why
this sits behind an interface rather than being called directly.

The docs site (api-football.com/documentation-v3) was Cloudflare-blocked
during planning (see DECISIONS.md, 2026-08-16). The response shapes mapped
here are from established API-FOOTBALL v3 structure, not a live fetch —
spot-check against real payloads before trusting this in production, and
note the `tackles_and_recoveries` field below is an explicit approximation
since API-FOOTBALL has no native "ball recoveries" stat.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from api.base import (
    CardColor,
    EventType,
    FixtureDTO,
    FixtureResultDTO,
    GoalType,
    MatchEventDTO,
    PlayerFixtureStatsDTO,
    ProviderStatusDTO,
)
from utils.logger import get_logger

log = get_logger(__name__)

_FINISHED_STATUSES = {"FT", "AET", "PEN"}


class ApiFootballError(RuntimeError):
    """Raised on any request/parse failure — callers (ScheduleService/ResultService)
    decide how to degrade (skip this cycle, alert, etc.); this client never
    silently returns partial/guessed data."""


class ApiFootballProvider:
    def __init__(self, base_url: str, api_key: str, timeout: int = 30) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"x-apisports-key": api_key},
            timeout=timeout,
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def _get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        try:
            response = await self._http.get(path, params=params)
        except httpx.RequestError as exc:
            raise ApiFootballError(f"Request to {path} failed: {exc}") from exc

        self._log_rate_limit(response)

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ApiFootballError(f"{path} returned {response.status_code}: {response.text[:300]}") from exc

        data = response.json()
        if data.get("errors"):
            raise ApiFootballError(f"{path} returned errors: {data['errors']}")
        return data

    def _log_rate_limit(self, response: httpx.Response) -> None:
        daily_remaining = response.headers.get("x-ratelimit-requests-remaining")
        minute_remaining = response.headers.get("X-RateLimit-Remaining")
        if daily_remaining is not None:
            log.debug(
                "api-football quota: daily_remaining=%s minute_remaining=%s",
                daily_remaining, minute_remaining,
            )

    # ─── Fixtures ────────────────────────────────────────────────────────────

    async def get_upcoming_fixtures(self, team_id: int, limit: int = 15) -> List[FixtureDTO]:
        data = await self._get("/fixtures", {"team": team_id, "next": limit})
        return [self._parse_fixture(row, team_id) for row in data["response"]]

    async def get_fixture_result(self, fixture_id: int) -> FixtureResultDTO:
        data = await self._get("/fixtures", {"id": fixture_id})
        rows = data["response"]
        if not rows:
            raise ApiFootballError(f"No fixture found for id={fixture_id}")
        row = rows[0]
        status_short = row["fixture"]["status"]["short"]
        goals = row["goals"]
        return FixtureResultDTO(
            provider_fixture_id=row["fixture"]["id"],
            final_home_score=goals["home"] if goals["home"] is not None else 0,
            final_away_score=goals["away"] if goals["away"] is not None else 0,
            status=status_short,
            is_finished=status_short in _FINISHED_STATUSES,
        )

    def _parse_fixture(self, row: Dict[str, Any], team_id: int) -> FixtureDTO:
        home = row["teams"]["home"]
        away = row["teams"]["away"]
        is_home = home["id"] == team_id
        opponent = away["name"] if is_home else home["name"]
        return FixtureDTO(
            provider_fixture_id=row["fixture"]["id"],
            competition=row["league"]["name"],
            kickoff_at=datetime.fromisoformat(row["fixture"]["date"]),
            opponent=opponent,
            is_home=is_home,
            status=row["fixture"]["status"]["short"],
        )

    # ─── Events (goals/cards) ────────────────────────────────────────────────

    async def get_fixture_events(self, fixture_id: int) -> List[MatchEventDTO]:
        data = await self._get("/fixtures/events", {"fixture": fixture_id})
        events: List[MatchEventDTO] = []
        for row in data["response"]:
            parsed = self._parse_event(row)
            if parsed is not None:
                events.append(parsed)
        return events

    def _parse_event(self, row: Dict[str, Any]) -> Optional[MatchEventDTO]:
        event_type_raw = row["type"]
        detail = row.get("detail", "")
        player = row.get("player") or {}
        minute = row["time"]["elapsed"] or 0

        if event_type_raw == "Goal":
            if detail == "Own Goal":
                goal_type = GoalType.OWN_GOAL
            elif detail == "Penalty":
                goal_type = GoalType.PENALTY
            else:
                goal_type = GoalType.NORMAL
            return MatchEventDTO(
                event_type=EventType.GOAL,
                provider_player_id=player.get("id"),
                player_name=player.get("name", "Unknown"),
                minute=minute,
                provider_team_id=row["team"]["id"],
                goal_type=goal_type,
            )
        if event_type_raw == "Card":
            color = CardColor.RED if "Red" in detail else CardColor.YELLOW
            return MatchEventDTO(
                event_type=EventType.CARD,
                provider_player_id=player.get("id"),
                player_name=player.get("name", "Unknown"),
                minute=minute,
                provider_team_id=row["team"]["id"],
                card_color=color,
            )
        return None  # substitutions, VAR notes, etc. — not modeled, not needed

    # ─── Per-player stats ────────────────────────────────────────────────────

    async def get_fixture_player_stats(self, fixture_id: int) -> List[PlayerFixtureStatsDTO]:
        data = await self._get("/fixtures/players", {"fixture": fixture_id})
        out: List[PlayerFixtureStatsDTO] = []
        for team_block in data["response"]:
            for entry in team_block["players"]:
                out.append(self._parse_player_stats(entry))
        return out

    def _parse_player_stats(self, entry: Dict[str, Any]) -> PlayerFixtureStatsDTO:
        player = entry["player"]
        stats = entry["statistics"][0] if entry["statistics"] else {}
        games = stats.get("games") or {}
        goals = stats.get("goals") or {}
        cards = stats.get("cards") or {}
        tackles = stats.get("tackles") or {}
        penalty = stats.get("penalty") or {}

        # No native "ball recoveries" stat in API-FOOTBALL — approximated as
        # tackles won + interceptions. Revisit against info.md's rule intent
        # once real payloads are available to validate against.
        recoveries_approx = (tackles.get("total") or 0) + (tackles.get("interceptions") or 0)

        return PlayerFixtureStatsDTO(
            provider_player_id=player["id"],
            player_name=player["name"],
            minutes=games.get("minutes") or 0,
            goals=goals.get("total") or 0,
            assists=goals.get("assists") or 0,
            yellow_cards=cards.get("yellow") or 0,
            red_cards=cards.get("red") or 0,
            saves=goals.get("saves") or 0,
            tackles_and_recoveries=recoveries_approx,
            goals_conceded=goals.get("conceded") or 0,
            penalty_missed=bool(penalty.get("missed")),
            penalty_saved=bool(penalty.get("saved")),
            player_of_the_match=False,  # API-FOOTBALL has no explicit POTM flag — see info.md follow-up
            own_goals=0,  # own goals surface via /fixtures/events, not per-player stats
        )

    # ─── Status ─────────────────────────────────────────────────────────────

    async def get_status(self) -> ProviderStatusDTO:
        data = await self._get("/status", {})
        response = data["response"]
        return ProviderStatusDTO(
            plan=response["subscription"]["plan"],
            requests_today=response["requests"]["current"],
            requests_limit_per_day=response["requests"]["limit_day"],
            active=response["subscription"]["active"],
        )
