"""Mod configuration commands — channels, squad list, manual match entry.

Manual match entry doubles as both the schedule bootstrap (before
ScheduleService/the daily sync job exists — roadmap step 10) and the
mod-override capability info.md §5 calls for either way, so it isn't
throwaway scaffolding.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

from bot.embeds import error_embed, match_added_embed, squad_list_embed
from db.models import Position
from db.repos import GuildConfigRepo, MatchRepo, PlayerRepo
from utils.logger import get_logger
from utils.permissions import is_owner_or_admin

if TYPE_CHECKING:
    from bot.bot import FCPLBot

log = get_logger(__name__)

_POSITION_LABELS = {
    Position.DEFENDER: "Defenders",
    Position.MIDFIELDER: "Midfielders",
    Position.FORWARD: "Forwards",
    Position.GOALKEEPER: "Goalkeepers (dormant — no squad slot in v1)",
}


class SetupCog(commands.Cog, name="Setup"):
    def __init__(self, bot: FCPLBot) -> None:
        self.bot = bot

    configure_group = app_commands.Group(
        name="configure", description="Configure bot settings", guild_only=True,
    )

    # ── Channels ─────────────────────────────────────────────────────────────

    @configure_group.command(name="channels", description="Set which channels the bot can be used in (up to 5)")
    @is_owner_or_admin()
    @app_commands.describe(
        channel1="First allowed channel", channel2="Second (optional)", channel3="Third (optional)",
        channel4="Fourth (optional)", channel5="Fifth (optional)",
    )
    async def configure_channels(
        self, interaction: discord.Interaction,
        channel1: discord.TextChannel,
        channel2: Optional[discord.TextChannel] = None,
        channel3: Optional[discord.TextChannel] = None,
        channel4: Optional[discord.TextChannel] = None,
        channel5: Optional[discord.TextChannel] = None,
    ) -> None:
        await interaction.response.defer()
        channels = [c for c in (channel1, channel2, channel3, channel4, channel5) if c is not None]
        async with self.bot.session_factory() as session:
            await GuildConfigRepo(session).set_allowed_channels(
                str(interaction.guild_id), [str(c.id) for c in channels]
            )
        await interaction.followup.send(
            f"Allowed channels set: {' '.join(c.mention for c in channels)}"
        )
        log.info("Allowed channels updated: guild=%s channels=%s", interaction.guild_id, [c.id for c in channels])

    # ── Squad management ───────────────────────────────────────────────────

    @configure_group.command(name="squad_add", description="Add a player to the squad list")
    @is_owner_or_admin()
    @app_commands.describe(name="Player name", position="Player's position")
    @app_commands.choices(position=[
        app_commands.Choice(name="Defender", value=Position.DEFENDER.value),
        app_commands.Choice(name="Midfielder", value=Position.MIDFIELDER.value),
        app_commands.Choice(name="Forward", value=Position.FORWARD.value),
    ])
    async def squad_add(
        self, interaction: discord.Interaction, name: str, position: app_commands.Choice[str],
    ) -> None:
        await interaction.response.defer()
        async with self.bot.session_factory() as session:
            player = await PlayerRepo(session).add(str(interaction.guild_id), name, Position(position.value))
        await interaction.followup.send(f"Added **{player.name}** ({position.name}) to the squad.")
        log.info("Player added: guild=%s name=%s position=%s", interaction.guild_id, name, position.value)

    @configure_group.command(name="squad_remove", description="Remove a player from the squad list by ID")
    @is_owner_or_admin()
    @app_commands.describe(player_id="Player ID — see /configure squad_list")
    async def squad_remove(self, interaction: discord.Interaction, player_id: int) -> None:
        await interaction.response.defer()
        async with self.bot.session_factory() as session:
            ok = await PlayerRepo(session).deactivate(str(interaction.guild_id), player_id)
        if not ok:
            await interaction.followup.send(embed=error_embed(f"No player with ID `{player_id}` found."))
            return
        await interaction.followup.send(f"Player `{player_id}` removed from the squad.")
        log.info("Player deactivated: guild=%s player_id=%s", interaction.guild_id, player_id)

    @configure_group.command(name="squad_list", description="Show the current squad list")
    async def squad_list(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        async with self.bot.session_factory() as session:
            players = await PlayerRepo(session).get_active(str(interaction.guild_id))

        by_position: dict = {label: [] for label in ("Defenders", "Midfielders", "Forwards")}
        for player in players:
            label = _POSITION_LABELS.get(player.position)
            if label in by_position:
                by_position[label].append(player)

        await interaction.followup.send(embed=squad_list_embed(interaction.guild.name, by_position))

    # ── Manual match entry ─────────────────────────────────────────────────

    @configure_group.command(
        name="match_add",
        description="Manually add a Real Madrid match (schedule bootstrap / correction)",
    )
    @is_owner_or_admin()
    @app_commands.describe(
        opponent="Opponent club name",
        competition="Competition (e.g. La Liga, Champions League)",
        kickoff_unix="Kickoff time as a Unix timestamp (seconds)",
        is_home="True if Real Madrid is the home side",
        provider_fixture_id="api-football.com fixture ID, if known (optional — use a negative placeholder if not)",
    )
    async def match_add(
        self, interaction: discord.Interaction, opponent: str, competition: str,
        kickoff_unix: int, is_home: bool, provider_fixture_id: Optional[int] = None,
    ) -> None:
        await interaction.response.defer()
        kickoff_at = datetime.utcfromtimestamp(kickoff_unix)

        async with self.bot.session_factory() as session:
            match = await MatchRepo(session).create(
                provider_fixture_id=provider_fixture_id or -int(datetime.utcnow().timestamp()),
                competition=competition, kickoff_at=kickoff_at, opponent=opponent, is_real_madrid_home=is_home,
            )
        await interaction.followup.send(embed=match_added_embed(match))
        log.info("Match added manually: guild=%s match_id=%s opponent=%s", interaction.guild_id, match.id, opponent)


async def setup(bot: FCPLBot) -> None:
    await bot.add_cog(SetupCog(bot))
