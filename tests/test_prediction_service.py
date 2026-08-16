from datetime import datetime, timedelta

import pytest

from db.repos import MatchRepo, PredictionRepo
from db.session import init_db
from services.prediction_service import PredictionService


@pytest.fixture
async def session():
    factory = await init_db("sqlite+aiosqlite:///:memory:")
    async with factory() as s:
        yield s


async def test_submit_before_kickoff_succeeds(session):
    match = await MatchRepo(session).create(1, "La Liga", datetime.utcnow() + timedelta(hours=1), "Barcelona", True)
    service = PredictionService(PredictionRepo(session))

    ok, error, prediction = await service.submit("guild-1", match, "user-1", 2, 1, [10], 3)
    assert ok is True
    assert error == ""
    assert prediction.predicted_home_score == 2


async def test_submit_after_kickoff_is_locked(session):
    match = await MatchRepo(session).create(1, "La Liga", datetime.utcnow() - timedelta(minutes=1), "Barcelona", True)
    service = PredictionService(PredictionRepo(session))

    ok, error, prediction = await service.submit("guild-1", match, "user-1", 2, 1, [10], 3)
    assert ok is False
    assert "locked" in error
    assert prediction is None


async def test_submit_exactly_at_kickoff_is_locked(session):
    kickoff = datetime.utcnow()
    match = await MatchRepo(session).create(1, "La Liga", kickoff, "Barcelona", True)
    service = PredictionService(PredictionRepo(session))

    ok, _, _ = await service.submit("guild-1", match, "user-1", 2, 1, [10], 3, now=kickoff)
    assert ok is False  # lock is exactly kickoff, not "up to but excluding" — info.md §4


async def test_negative_score_rejected(session):
    match = await MatchRepo(session).create(1, "La Liga", datetime.utcnow() + timedelta(hours=1), "Barcelona", True)
    service = PredictionService(PredictionRepo(session))

    ok, error, _ = await service.submit("guild-1", match, "user-1", -1, 0, [], 0)
    assert ok is False
    assert "negative" in error


async def test_resubmitting_before_lock_overwrites_previous_pick(session):
    match = await MatchRepo(session).create(1, "La Liga", datetime.utcnow() + timedelta(hours=1), "Barcelona", True)
    service = PredictionService(PredictionRepo(session))

    await service.submit("guild-1", match, "user-1", 1, 1, [], 2)
    ok, _, prediction = await service.submit("guild-1", match, "user-1", 3, 0, [10, 10], 5)
    assert ok is True
    assert prediction.predicted_home_score == 3
    assert prediction.predicted_scorer_ids == [10, 10]

    all_predictions = await PredictionRepo(session).get_all_for_match(match.id)
    assert len(all_predictions) == 1  # still one row, not two
