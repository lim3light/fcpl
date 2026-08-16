from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from bot.embeds import match_select_prompt_embed, no_open_matches_embed
from bot.views.predict_views import MatchSelectView
from db.repos import MatchRepo
from utils.logger import get_logger
from utils.permissions import channel_allowed

if TYPE_CHECKING:
    from bot.bot import FCPLBot

log = get_logger(__name__)


class PredictCog(commands.Cog, name="Predict"):
    def __init__(self, bot: FCPLBot) -> None:
        self.bot = bot

    predict_group = app_commands.Group(name="predict", description="Game 1 — predict a Real Madrid match", guild_only=True)

    @predict_group.command(name="score", description="Predict the scoreline, cards, and goalscorers for an upcoming match")
    @channel_allowed()
    async def score(self, interaction: discord.Interaction) -> None:
        async with self.bot.session_factory() as session:
            matches = await MatchRepo(session).get_open_for_predictions(str(interaction.guild_id))

        if not matches:
            await interaction.response.send_message(embed=no_open_matches_embed(), ephemeral=True)
            return

        await interaction.response.send_message(
            embed=match_select_prompt_embed(matches), view=MatchSelectView(matches), ephemeral=True,
        )
        log.info("predict score opened: user=%s guild=%s matches=%d", interaction.user.id, interaction.guild_id, len(matches))


async def setup(bot: FCPLBot) -> None:
    await bot.add_cog(PredictCog(bot))
