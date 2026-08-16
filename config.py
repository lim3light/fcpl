from __future__ import annotations

from typing import List, Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Discord
    DISCORD_TOKEN: str = Field(
        validation_alias=AliasChoices("DISCORD_TOKEN", "DISCORD_BOT_TOKEN"),
    )
    GUILD_ID: Optional[int] = None  # set for instant guild-scoped slash command sync during dev
    OWNER_IDS: str = ""  # comma-separated Discord user IDs, bypass all guild permission checks

    @property
    def owner_ids(self) -> List[int]:
        return [int(p.strip()) for p in self.OWNER_IDS.split(",") if p.strip()]

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./fcpl.db"

    # Sports data provider — see ARCHITECTURE.md §External API layer / DECISIONS.md
    SPORTS_DATA_PROVIDER: str = "api_football"
    API_KEY: str = Field(validation_alias=AliasChoices("API_KEY", "SPORTS_DATA_API_KEY"))
    SPORTS_DATA_BASE_URL: str = "https://v3.football.api-sports.io"
    SPORTS_DATA_TIMEOUT: int = 30  # seconds
    TEAM_ID: int = 541  # Real Madrid in API-FOOTBALL, confirmed 2026-08-16; still config, not a literal in code

    # Schedule/result sync cadence
    SCHEDULE_SYNC_HOUR_UTC: int = 6  # one call/day
    RESULT_SYNC_INTERVAL_MINUTES: int = 30  # checks for finished matches needing a result pull


settings = Settings()
