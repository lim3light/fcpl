"""
Thin repos — one class per aggregate, each method does exactly one query,
no business logic. Services call these; these never call services. See
CLAUDE.md §Persistence conventions.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import GuildConfig, Match, MatchStatus, Player, Position, Prediction


class GuildConfigRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_create(self, guild_id: str) -> GuildConfig:
        config = await self._session.get(GuildConfig, guild_id)
        if config is None:
            config = GuildConfig(guild_id=guild_id)
            self._session.add(config)
            await self._session.commit()
            await self._session.refresh(config)
        return config

    async def set_allowed_channels(self, guild_id: str, channel_ids: List[str]) -> None:
        config = await self.get_or_create(guild_id)
        config.allowed_channel_ids = channel_ids
        await self._session.commit()

    async def set_beta_feature(self, guild_id: str, feature: str, enabled: bool) -> None:
        config = await self.get_or_create(guild_id)
        features = set(config.beta_features)
        if enabled:
            features.add(feature)
        else:
            features.discard(feature)
        config.beta_features = list(features)
        await self._session.commit()


class PlayerRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, guild_id: str, name: str, position: Position) -> Player:
        player = Player(guild_id=guild_id, name=name, position=position)
        self._session.add(player)
        await self._session.commit()
        await self._session.refresh(player)
        return player

    async def deactivate(self, guild_id: str, player_id: int) -> bool:
        player = await self._session.get(Player, player_id)
        if player is None or player.guild_id != guild_id:
            return False
        player.active = False
        await self._session.commit()
        return True

    async def get_active(self, guild_id: str, position: Optional[Position] = None) -> List[Player]:
        stmt = select(Player).where(Player.guild_id == guild_id, Player.active.is_(True))
        if position is not None:
            stmt = stmt.where(Player.position == position)
        stmt = stmt.order_by(Player.name)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, player_id: int) -> Optional[Player]:
        return await self._session.get(Player, player_id)


class MatchRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, provider_fixture_id: int, competition: str, kickoff_at: datetime,
        opponent: str, is_real_madrid_home: bool,
    ) -> Match:
        match = Match(
            provider_fixture_id=provider_fixture_id, competition=competition,
            kickoff_at=kickoff_at, opponent=opponent, is_real_madrid_home=is_real_madrid_home,
        )
        self._session.add(match)
        await self._session.commit()
        await self._session.refresh(match)
        return match

    async def get_by_id(self, match_id: int) -> Optional[Match]:
        return await self._session.get(Match, match_id)

    async def get_open_for_predictions(self, guild_id: str) -> List[Match]:
        """Matches not yet locked (kickoff hasn't passed), soonest first.

        guild_id is accepted for interface symmetry with other repos even
        though Match rows are global (see ARCHITECTURE.md) — every guild
        sees the same open-match list.
        """
        stmt = (
            select(Match)
            .where(Match.status == MatchStatus.SCHEDULED, Match.kickoff_at > datetime.utcnow())
            .order_by(Match.kickoff_at)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def set_result(
        self, match_id: int, final_home_score: int, final_away_score: int, is_manual_override: bool = False,
    ) -> Optional[Match]:
        match = await self._session.get(Match, match_id)
        if match is None:
            return None
        match.final_home_score = final_home_score
        match.final_away_score = final_away_score
        match.status = MatchStatus.FINISHED
        match.is_manual_override = is_manual_override
        await self._session.commit()
        await self._session.refresh(match)
        return match

    async def set_kickoff(self, match_id: int, kickoff_at: datetime) -> Optional[Match]:
        match = await self._session.get(Match, match_id)
        if match is None:
            return None
        match.kickoff_at = kickoff_at
        await self._session.commit()
        await self._session.refresh(match)
        return match


class PredictionRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, guild_id: str, match_id: int, user_id: str) -> Optional[Prediction]:
        stmt = select(Prediction).where(
            Prediction.guild_id == guild_id, Prediction.match_id == match_id, Prediction.user_id == user_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(
        self, guild_id: str, match_id: int, user_id: str,
        predicted_home_score: int, predicted_away_score: int,
        predicted_scorer_ids: List[int], predicted_cards: int,
    ) -> Prediction:
        """Predictions are editable up until lock (kickoff) — re-submitting
        before then overwrites the previous pick rather than being rejected,
        unlike the prior bot's one-shot verification-pending guard. See
        info.md §4 — predictions are open, not hidden, until kickoff."""
        existing = await self.get(guild_id, match_id, user_id)
        if existing is not None:
            existing.predicted_home_score = predicted_home_score
            existing.predicted_away_score = predicted_away_score
            existing.predicted_scorer_ids = predicted_scorer_ids
            existing.predicted_cards = predicted_cards
            await self._session.commit()
            await self._session.refresh(existing)
            return existing

        prediction = Prediction(
            guild_id=guild_id, match_id=match_id, user_id=user_id,
            predicted_home_score=predicted_home_score, predicted_away_score=predicted_away_score,
            predicted_scorer_ids=predicted_scorer_ids, predicted_cards=predicted_cards,
        )
        self._session.add(prediction)
        await self._session.commit()
        await self._session.refresh(prediction)
        return prediction

    async def get_all_for_match(self, match_id: int) -> List[Prediction]:
        stmt = select(Prediction).where(Prediction.match_id == match_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
