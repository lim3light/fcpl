"""Repo tests against a real in-memory SQLite DB — no mocking needed."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from db.models import Position
from db.repos import GuildConfigRepo, MatchRepo, PlayerRepo, PredictionRepo
from db.session import init_db


@pytest.fixture
async def session_factory() -> async_sessionmaker:
    return await init_db("sqlite+aiosqlite:///:memory:")


@pytest.fixture
async def session(session_factory):
    async with session_factory() as s:
        yield s


# ─── GuildConfigRepo ────────────────────────────────────────────────────────────

async def test_get_or_create_returns_defaults_on_first_call(session):
    repo = GuildConfigRepo(session)
    config = await repo.get_or_create("guild-1")
    assert config.guild_id == "guild-1"
    assert config.allowed_channel_ids == []
    assert config.beta_features == []


async def test_get_or_create_is_idempotent(session):
    repo = GuildConfigRepo(session)
    first = await repo.get_or_create("guild-1")
    await repo.set_allowed_channels("guild-1", ["123"])
    second = await repo.get_or_create("guild-1")
    assert second.allowed_channel_ids == ["123"]


async def test_beta_feature_toggle_add_and_remove(session):
    repo = GuildConfigRepo(session)
    await repo.set_beta_feature("guild-1", "captain", True)
    config = await repo.get_or_create("guild-1")
    assert "captain" in config.beta_features

    await repo.set_beta_feature("guild-1", "captain", False)
    config = await repo.get_or_create("guild-1")
    assert "captain" not in config.beta_features


# ─── PlayerRepo ─────────────────────────────────────────────────────────────────

async def test_add_and_get_active_players_filtered_by_position(session):
    repo = PlayerRepo(session)
    await repo.add("guild-1", "Militao", Position.DEFENDER)
    await repo.add("guild-1", "Bellingham", Position.MIDFIELDER)

    defenders = await repo.get_active("guild-1", Position.DEFENDER)
    assert [p.name for p in defenders] == ["Militao"]

    all_active = await repo.get_active("guild-1")
    assert len(all_active) == 2


async def test_deactivate_excludes_player_from_active_list(session):
    repo = PlayerRepo(session)
    player = await repo.add("guild-1", "Vinicius", Position.FORWARD)

    ok = await repo.deactivate("guild-1", player.id)
    assert ok is True
    assert await repo.get_active("guild-1") == []


async def test_deactivate_wrong_guild_returns_false(session):
    repo = PlayerRepo(session)
    player = await repo.add("guild-1", "Vinicius", Position.FORWARD)
    ok = await repo.deactivate("guild-2", player.id)
    assert ok is False


# ─── MatchRepo ──────────────────────────────────────────────────────────────────

async def test_create_and_get_open_matches_ordered_by_kickoff(session):
    repo = MatchRepo(session)
    later = await repo.create(1, "La Liga", datetime.utcnow() + timedelta(days=2), "Barcelona", True)
    sooner = await repo.create(2, "Copa del Rey", datetime.utcnow() + timedelta(days=1), "Sevilla", False)

    open_matches = await repo.get_open_for_predictions("guild-1")
    assert [m.id for m in open_matches] == [sooner.id, later.id]


async def test_past_kickoff_match_excluded_from_open_list():
    factory = await init_db("sqlite+aiosqlite:///:memory:")
    async with factory() as session:
        repo = MatchRepo(session)
        await repo.create(1, "La Liga", datetime.utcnow() - timedelta(hours=1), "Barcelona", True)
        assert await repo.get_open_for_predictions("guild-1") == []


async def test_set_result_marks_finished(session):
    repo = MatchRepo(session)
    match = await repo.create(1, "La Liga", datetime.utcnow() + timedelta(days=1), "Barcelona", True)
    updated = await repo.set_result(match.id, 3, 1)
    assert updated.final_home_score == 3
    assert updated.status.value == "finished"


async def test_set_kickoff_overrides_time(session):
    repo = MatchRepo(session)
    match = await repo.create(1, "La Liga", datetime.utcnow() + timedelta(days=1), "Barcelona", True)
    new_time = datetime.utcnow() + timedelta(days=3)
    updated = await repo.set_kickoff(match.id, new_time)
    assert updated.kickoff_at == new_time


# ─── PredictionRepo ─────────────────────────────────────────────────────────────

async def test_upsert_creates_then_overwrites_same_prediction(session):
    match_repo = MatchRepo(session)
    match = await match_repo.create(1, "La Liga", datetime.utcnow() + timedelta(days=1), "Barcelona", True)

    repo = PredictionRepo(session)
    first = await repo.upsert("guild-1", match.id, "user-1", 2, 0, [10], 3)
    assert first.predicted_home_score == 2

    second = await repo.upsert("guild-1", match.id, "user-1", 3, 1, [10, 20], 4)
    assert second.id == first.id  # same row, not a new one
    assert second.predicted_home_score == 3
    assert second.predicted_scorer_ids == [10, 20]

    all_for_match = await repo.get_all_for_match(match.id)
    assert len(all_for_match) == 1
