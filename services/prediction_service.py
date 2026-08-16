"""PredictionService — validates and persists a Game 1 prediction. See
ARCHITECTURE.md §Service layer. No Discord UI here — bot/cogs/predict_cog.py
and bot/views own that; this only knows about DB rows and plain values."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Tuple

from db.models import Match, Prediction
from db.repos import PredictionRepo


class PredictionService:
    def __init__(self, repo: PredictionRepo) -> None:
        self._repo = repo

    async def submit(
        self, guild_id: str, match: Match, user_id: str,
        predicted_home_score: int, predicted_away_score: int,
        predicted_scorer_ids: List[int], predicted_cards: int,
        now: Optional[datetime] = None,
    ) -> Tuple[bool, str, Optional[Prediction]]:
        """Returns (success, error_message, prediction). Locked at exactly
        kickoff — info.md §4, resolved 2026-08-16 — no separate deadline."""
        now = now or datetime.utcnow()
        if now >= match.kickoff_at:
            return False, "Predictions for this match are locked — kickoff has passed.", None

        if predicted_home_score < 0 or predicted_away_score < 0:
            return False, "Scores can't be negative.", None
        if predicted_cards < 0:
            return False, "Card count can't be negative.", None

        prediction = await self._repo.upsert(
            guild_id=guild_id, match_id=match.id, user_id=user_id,
            predicted_home_score=predicted_home_score, predicted_away_score=predicted_away_score,
            predicted_scorer_ids=predicted_scorer_ids, predicted_cards=predicted_cards,
        )
        return True, "", prediction
