"""
FCPLBot — main bot class. See CLAUDE.md §Target architecture for the wiring
discipline this follows.

Unlike the prior Mongo-based bot (one shared client, safe to reuse across
concurrent requests), an async SQLAlchemy AsyncSession is *not* safe to
share across concurrent interactions. So instead of storing repos as bot
attributes, the bot stores a `session_factory` — cogs open a short-lived
session per command (`async with self.bot.session_factory() as session:`)
and construct repos against it there. The long-lived sports-data provider
(one HTTP client, safe to share) *is* a bot attribute, same as the prior
bot's OpenRouterClient.
"""
from __future__ import annotations

import discord
from discord.ext import commands

from api.football_provider import ApiFootballProvider
from config import settings
from db.session import close_db, init_db
from utils.logger import get_logger

log = get_logger(__name__)

COGS = [
    "bot.cogs.setup_cog",
    "bot.cogs.predict_cog",
]

INTENTS = discord.Intents.default()  # no privileged intents needed — see README.md


class FCPLBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix=commands.when_mentioned, intents=INTENTS, help_command=None)
        self.session_factory = None  # set in setup_hook
        self.provider: ApiFootballProvider

    async def setup_hook(self) -> None:
        self.session_factory = await init_db()

        if settings.SPORTS_DATA_PROVIDER != "api_football":
            raise RuntimeError(
                f"Unknown SPORTS_DATA_PROVIDER={settings.SPORTS_DATA_PROVIDER!r} — "
                "only 'api_football' is implemented. See ARCHITECTURE.md §External API layer."
            )
        self.provider = ApiFootballProvider(
            base_url=settings.SPORTS_DATA_BASE_URL,
            api_key=settings.API_KEY,
            timeout=settings.SPORTS_DATA_TIMEOUT,
        )

        for cog in COGS:
            try:
                await self.load_extension(cog)
                log.info("Loaded cog: %s", cog)
            except Exception as exc:
                log.error("Failed to load cog %s: %s", cog, exc, exc_info=True)

        if settings.GUILD_ID:
            guild_obj = discord.Object(id=settings.GUILD_ID)
            self.tree.copy_global_to(guild=guild_obj)
            await self.tree.sync(guild=guild_obj)
            log.info("Slash commands synced to guild %s", settings.GUILD_ID)
        else:
            await self.tree.sync()
            log.info("Slash commands synced globally")

    async def on_ready(self) -> None:
        assert self.user is not None
        log.info("Bot ready: %s (ID: %s)", self.user, self.user.id)

    async def close(self) -> None:
        await self.provider.close()
        await close_db()
        await super().close()
        log.info("Bot shut down cleanly.")
