import asyncio
import sys

from bot.bot import FCPLBot
from config import settings
from utils.logger import get_logger

log = get_logger("main")


async def main() -> None:
    bot = FCPLBot()
    async with bot:
        await bot.start(settings.DISCORD_TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Interrupted — shutting down.")
        sys.exit(0)
