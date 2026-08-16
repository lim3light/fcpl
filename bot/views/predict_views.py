"""
Views/modals for the /predict score flow.

Discord modals can't contain Select components (TextInput only) — so goal-
scorer picking can't live inside the same modal as the score/cards entry.
Flow: MatchSelectView (Select) -> ScorePredictionModal (TextInput x3) ->
FirstScorerSelectView (Select) -> [OtherScorersSelectView (multi-Select),
only if more than one RM goal was predicted]. Each step is a separate
interaction response, same layered pattern as the prior bot's
FanPreCheckView -> DualTeamModal chain (see CLAUDE.md nuance #3 — this
works because each step responds to a *fresh, unresponded* interaction,
not because Discord allows modal-from-modal chaining).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, List

import discord

from bot.embeds import error_embed, prediction_confirmation_embed
from db.models import Match, Player
from db.repos import PlayerRepo, PredictionRepo
from services.prediction_service import PredictionService

if TYPE_CHECKING:
    from bot.bot import FCPLBot


def _rm_goals_predicted(match: Match, home_score: int, away_score: int) -> int:
    return home_score if match.is_real_madrid_home else away_score


class MatchSelectView(discord.ui.View):
    def __init__(self, matches: List[Match]) -> None:
        super().__init__(timeout=600)
        self._matches = {str(m.id): m for m in matches}
        select = discord.ui.Select(
            placeholder="Choose a match...",
            options=[
                discord.SelectOption(
                    label=f"Real Madrid {'vs' if m.is_real_madrid_home else '@'} {m.opponent}"[:100],
                    description=f"{m.competition} — kickoff soon"[:100],
                    value=str(m.id),
                )
                for m in matches[:25]
            ],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        match_id = interaction.data["values"][0]
        match = self._matches[match_id]
        await interaction.response.send_modal(ScorePredictionModal(match))


class ScorePredictionModal(discord.ui.Modal):
    def __init__(self, match: Match) -> None:
        super().__init__(title="Predict the score", timeout=600)
        self._match = match

        home_label = "Real Madrid" if match.is_real_madrid_home else match.opponent
        away_label = match.opponent if match.is_real_madrid_home else "Real Madrid"

        self._home_input = discord.ui.TextInput(
            label=f"{home_label[:39]} goals", placeholder="e.g. 2", max_length=2,
        )
        self._away_input = discord.ui.TextInput(
            label=f"{away_label[:39]} goals", placeholder="e.g. 1", max_length=2,
        )
        self._cards_input = discord.ui.TextInput(
            label="Total cards in the match", placeholder="e.g. 4", max_length=2,
        )
        self.add_item(self._home_input)
        self.add_item(self._away_input)
        self.add_item(self._cards_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            home_score = int(self._home_input.value)
            away_score = int(self._away_input.value)
            cards = int(self._cards_input.value)
        except ValueError:
            await interaction.response.send_message(
                embed=error_embed("Scores and cards must be whole numbers."), ephemeral=True,
            )
            return

        rm_goals = _rm_goals_predicted(self._match, home_score, away_score)
        if rm_goals == 0:
            await _finalize_prediction(interaction, self._match, home_score, away_score, cards, [])
            return

        bot: FCPLBot = interaction.client
        async with bot.session_factory() as session:
            active_players = await PlayerRepo(session).get_active(str(interaction.guild_id))

        if not active_players:
            await interaction.response.send_message(
                embed=error_embed("No squad configured yet — ask a mod to run /configure squad_add."),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"Who scores **first** for Real Madrid? ({rm_goals} goal(s) predicted)",
            view=FirstScorerSelectView(self._match, home_score, away_score, cards, rm_goals, active_players),
            ephemeral=True,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        msg = "Something went wrong while submitting. Please try again."
        if interaction.response.is_done():
            await interaction.followup.send(embed=error_embed(msg), ephemeral=True)
        else:
            await interaction.response.send_message(embed=error_embed(msg), ephemeral=True)


class FirstScorerSelectView(discord.ui.View):
    def __init__(
        self, match: Match, home_score: int, away_score: int, cards: int,
        rm_goals: int, players: List[Player],
    ) -> None:
        super().__init__(timeout=600)
        self._match, self._home, self._away, self._cards, self._rm_goals = match, home_score, away_score, cards, rm_goals
        self._players = {str(p.id): p for p in players}

        select = discord.ui.Select(
            placeholder="First goalscorer...",
            options=[discord.SelectOption(label=p.name[:100], value=str(p.id)) for p in players[:25]],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        first_scorer_id = int(interaction.data["values"][0])

        if self._rm_goals == 1:
            await interaction.response.defer(ephemeral=True)
            await _finalize_prediction(
                interaction, self._match, self._home, self._away, self._cards, [first_scorer_id],
            )
            return

        remaining_players = [p for p in self._players.values() if p.id != first_scorer_id]
        await interaction.response.edit_message(
            content=f"Who else scores for Real Madrid? (pick {self._rm_goals - 1} more)",
            view=OtherScorersSelectView(
                self._match, self._home, self._away, self._cards,
                first_scorer_id, self._rm_goals - 1, remaining_players,
            ),
        )


class OtherScorersSelectView(discord.ui.View):
    def __init__(
        self, match: Match, home_score: int, away_score: int, cards: int,
        first_scorer_id: int, remaining_goals: int, players: List[Player],
    ) -> None:
        super().__init__(timeout=600)
        self._match, self._home, self._away, self._cards = match, home_score, away_score, cards
        self._first_scorer_id, self._remaining_goals = first_scorer_id, remaining_goals

        max_values = min(remaining_goals, len(players), 25)
        select = discord.ui.Select(
            placeholder=f"Pick {remaining_goals} more scorer(s)...",
            min_values=max_values, max_values=max_values,
            options=[discord.SelectOption(label=p.name[:100], value=str(p.id)) for p in players[:25]],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        others = [int(v) for v in interaction.data["values"]]
        # Duplicates across goal-tallies (a hat-trick pick) aren't expressible
        # in one multi-select pass — a v1 limitation, not a bug: a player can
        # only be picked once here. Fine for now; revisit if this matters in
        # practice (see ARCHITECTURE.md build roadmap for known follow-ups).
        await interaction.response.defer(ephemeral=True)
        await _finalize_prediction(
            interaction, self._match, self._home, self._away, self._cards,
            [self._first_scorer_id] + others,
        )


async def _finalize_prediction(
    interaction: discord.Interaction, match: Match, home_score: int, away_score: int,
    cards: int, scorer_ids: List[int],
) -> None:
    bot: FCPLBot = interaction.client
    async with bot.session_factory() as session:
        service = PredictionService(PredictionRepo(session))
        ok, error_msg, prediction = await service.submit(
            guild_id=str(interaction.guild_id), match=match, user_id=str(interaction.user.id),
            predicted_home_score=home_score, predicted_away_score=away_score,
            predicted_scorer_ids=scorer_ids, predicted_cards=cards,
        )
        if not ok:
            await interaction.followup.send(embed=error_embed(error_msg), ephemeral=True)
            return

        scorer_names: List[str] = []
        if scorer_ids:
            player_repo = PlayerRepo(session)
            for player_id in scorer_ids:
                player = await player_repo.get_by_id(player_id)
                scorer_names.append(player.name if player else f"Unknown ({player_id})")

    await interaction.followup.send(
        embed=prediction_confirmation_embed(match, prediction, scorer_names), ephemeral=True,
    )
