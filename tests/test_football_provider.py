"""
Tests for ApiFootballProvider against representative API-FOOTBALL v3 response
payloads (see api/football_provider.py docstring — these shapes are from
established API-FOOTBALL structure, not a live-verified fetch; update these
fixtures if a real payload turns out to differ).

Uses httpx.MockTransport instead of a live HTTP call or a new mocking
dependency.
"""
from datetime import datetime

import httpx
import pytest

from api.base import CardColor, EventType, GoalType
from api.football_provider import ApiFootballError, ApiFootballProvider

TEAM_ID = 541  # Real Madrid, confirmed 2026-08-16


def _envelope(response):
    return {"get": "x", "parameters": {}, "errors": [], "results": len(response) if isinstance(response, list) else 1, "response": response}


FIXTURES_RESPONSE = _envelope([
    {
        "fixture": {"id": 12345, "date": "2026-09-01T19:00:00+00:00", "status": {"short": "NS", "long": "Not Started", "elapsed": None}},
        "league": {"id": 140, "name": "La Liga", "season": 2026, "round": "Regular Season - 3"},
        "teams": {
            "home": {"id": TEAM_ID, "name": "Real Madrid", "winner": None},
            "away": {"id": 529, "name": "Barcelona", "winner": None},
        },
        "goals": {"home": None, "away": None},
    },
])

FINISHED_FIXTURE_RESPONSE = _envelope([
    {
        "fixture": {"id": 12345, "date": "2026-09-01T19:00:00+00:00", "status": {"short": "FT", "long": "Match Finished", "elapsed": 90}},
        "league": {"id": 140, "name": "La Liga"},
        "teams": {"home": {"id": TEAM_ID, "name": "Real Madrid"}, "away": {"id": 529, "name": "Barcelona"}},
        "goals": {"home": 3, "away": 1},
    },
])

EVENTS_RESPONSE = _envelope([
    {
        "time": {"elapsed": 23, "extra": None},
        "team": {"id": TEAM_ID, "name": "Real Madrid"},
        "player": {"id": 874, "name": "Vinícius Júnior"},
        "assist": {"id": 306, "name": "Jude Bellingham"},
        "type": "Goal",
        "detail": "Normal Goal",
    },
    {
        "time": {"elapsed": 40, "extra": None},
        "team": {"id": 529, "name": "Barcelona"},
        "player": {"id": 999, "name": "Some Opponent"},
        "assist": {"id": None, "name": None},
        "type": "Goal",
        "detail": "Penalty",
    },
    {
        "time": {"elapsed": 55, "extra": None},
        "team": {"id": TEAM_ID, "name": "Real Madrid"},
        "player": {"id": 111, "name": "Some Defender"},
        "assist": {"id": None, "name": None},
        "type": "Card",
        "detail": "Yellow Card",
    },
    {
        "time": {"elapsed": 70, "extra": None},
        "team": {"id": 529, "name": "Barcelona"},
        "player": {"id": 222, "name": "Own Goal Guy"},
        "assist": {"id": None, "name": None},
        "type": "Goal",
        "detail": "Own Goal",
    },
    {
        # substitution — not modeled, should be silently dropped
        "time": {"elapsed": 75, "extra": None},
        "team": {"id": TEAM_ID, "name": "Real Madrid"},
        "player": {"id": 333, "name": "Sub On"},
        "assist": {"id": 444, "name": "Sub Off"},
        "type": "subst",
        "detail": "Substitution 1",
    },
])

PLAYER_STATS_RESPONSE = _envelope([
    {
        "team": {"id": TEAM_ID, "name": "Real Madrid"},
        "players": [
            {
                "player": {"id": 874, "name": "Vinícius Júnior"},
                "statistics": [{
                    "games": {"minutes": 90, "position": "F", "rating": "8.2"},
                    "goals": {"total": 1, "conceded": 0, "assists": 0, "saves": None},
                    "cards": {"yellow": 0, "red": 0},
                    "tackles": {"total": 1, "blocks": 0, "interceptions": 0},
                    "penalty": {"missed": 0, "saved": None},
                }],
            },
        ],
    },
])

STATUS_RESPONSE = {
    "get": "status", "parameters": [], "errors": [], "results": 1,
    "response": {
        "account": {"firstname": "x", "lastname": "y", "email": "x@y.com"},
        "subscription": {"plan": "Free", "end": "2026-04-10T23:24:27+00:00", "active": True},
        "requests": {"current": 12, "limit_day": 100},
    },
}


def _provider_with(json_by_path: dict) -> ApiFootballProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        return httpx.Response(200, json=json_by_path[path])

    provider = ApiFootballProvider(base_url="https://v3.football.api-sports.io", api_key="dummy")
    provider._http = httpx.AsyncClient(
        base_url="https://v3.football.api-sports.io",
        transport=httpx.MockTransport(handler),
    )
    return provider


@pytest.mark.asyncio
async def test_get_upcoming_fixtures_parses_opponent_and_home_flag():
    provider = _provider_with({"/fixtures": FIXTURES_RESPONSE})
    fixtures = await provider.get_upcoming_fixtures(TEAM_ID, limit=15)
    assert len(fixtures) == 1
    f = fixtures[0]
    assert f.provider_fixture_id == 12345
    assert f.opponent == "Barcelona"
    assert f.is_home is True
    assert f.kickoff_at == datetime.fromisoformat("2026-09-01T19:00:00+00:00")
    await provider.close()


@pytest.mark.asyncio
async def test_get_fixture_result_marks_finished_and_parses_score():
    provider = _provider_with({"/fixtures": FINISHED_FIXTURE_RESPONSE})
    result = await provider.get_fixture_result(12345)
    assert result.final_home_score == 3
    assert result.final_away_score == 1
    assert result.is_finished is True
    await provider.close()


@pytest.mark.asyncio
async def test_get_fixture_result_not_finished_for_scheduled_match():
    provider = _provider_with({"/fixtures": FIXTURES_RESPONSE})
    result = await provider.get_fixture_result(12345)
    assert result.is_finished is False
    assert result.final_home_score == 0  # null score coerced to 0, not None


@pytest.mark.asyncio
async def test_get_fixture_events_parses_goals_and_cards_and_drops_unmodeled_types():
    provider = _provider_with({"/fixtures/events": EVENTS_RESPONSE})
    events = await provider.get_fixture_events(12345)
    assert len(events) == 4  # substitution dropped

    goal = events[0]
    assert goal.event_type == EventType.GOAL
    assert goal.goal_type == GoalType.NORMAL
    assert goal.provider_team_id == TEAM_ID
    assert goal.player_name == "Vinícius Júnior"

    penalty_goal = events[1]
    assert penalty_goal.goal_type == GoalType.PENALTY

    card = events[2]
    assert card.event_type == EventType.CARD
    assert card.card_color == CardColor.YELLOW

    own_goal = events[3]
    assert own_goal.goal_type == GoalType.OWN_GOAL
    await provider.close()


@pytest.mark.asyncio
async def test_get_fixture_player_stats_parses_core_fields():
    provider = _provider_with({"/fixtures/players": PLAYER_STATS_RESPONSE})
    stats = await provider.get_fixture_player_stats(12345)
    assert len(stats) == 1
    s = stats[0]
    assert s.player_name == "Vinícius Júnior"
    assert s.minutes == 90
    assert s.goals == 1
    assert s.yellow_cards == 0
    await provider.close()


@pytest.mark.asyncio
async def test_get_status_parses_quota_info():
    provider = _provider_with({"/status": STATUS_RESPONSE})
    status = await provider.get_status()
    assert status.plan == "Free"
    assert status.requests_today == 12
    assert status.requests_limit_per_day == 100
    assert status.active is True
    await provider.close()


@pytest.mark.asyncio
async def test_api_error_envelope_raises_apifootballerror():
    error_response = {"get": "fixtures", "parameters": {}, "errors": ["Invalid API key"], "results": 0, "response": []}
    provider = _provider_with({"/fixtures": error_response})
    with pytest.raises(ApiFootballError):
        await provider.get_upcoming_fixtures(TEAM_ID)
    await provider.close()


@pytest.mark.asyncio
async def test_http_error_status_raises_apifootballerror():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="Forbidden")

    provider = ApiFootballProvider(base_url="https://v3.football.api-sports.io", api_key="dummy")
    provider._http = httpx.AsyncClient(
        base_url="https://v3.football.api-sports.io", transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ApiFootballError):
        await provider.get_status()
    await provider.close()
