"""Permission checks shared across cogs. See CLAUDE.md — same owner-override
pattern as the prior bot's owner_control.py, adapted for this project."""
from __future__ import annotations

from typing import Callable

import discord
from discord import app_commands

from config import settings
from db.repos import GuildConfigRepo


def is_owner_or_admin() -> Callable:
    async def predicate(interaction: discord.Interaction) -> bool:
        if interaction.user.id in settings.owner_ids:
            return True
        if interaction.user.guild_permissions.administrator:
            return True
        await interaction.response.send_message(
            "You need **Administrator** permissions or be the bot owner to use this command.",
            ephemeral=True,
        )
        return False

    return app_commands.check(predicate)


def channel_allowed() -> Callable:
    """
    Restricts non-mod commands to the guild's allowed-channel list, if one
    is configured. An empty list means "not configured yet" — no
    restriction, rather than locking a fresh guild out of every channel
    before a mod has run /configure channels.
    """
    async def predicate(interaction: discord.Interaction) -> bool:
        bot = interaction.client
        async with bot.session_factory() as session:
            config = await GuildConfigRepo(session).get_or_create(str(interaction.guild_id))

        if not config.allowed_channel_ids:
            return True
        if str(interaction.channel_id) in config.allowed_channel_ids:
            return True

        await interaction.response.send_message(
            "This command can't be used in this channel.", ephemeral=True,
        )
        return False

    return app_commands.check(predicate)
