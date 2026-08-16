"""Async SQLAlchemy engine/session setup. See db/models.py for schema."""
from __future__ import annotations

from typing import Optional

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config import settings
from db.models import Base
from utils.logger import get_logger

log = get_logger(__name__)

_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


async def init_db(database_url: Optional[str] = None) -> async_sessionmaker[AsyncSession]:
    """Create the engine, create tables if they don't exist, return a session factory.

    Table creation here is a v1 convenience for a schema with no data yet —
    once real data exists, schema changes go through Alembic migrations
    (see ARCHITECTURE.md §DB layer), not this create_all() call.
    """
    global _engine, _session_factory

    _engine = create_async_engine(database_url or settings.DATABASE_URL, future=True)
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    log.info("Database initialised: %s", database_url or settings.DATABASE_URL)
    return _session_factory


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        raise RuntimeError("DB not initialised. Call init_db() first.")
    return _session_factory


async def close_db() -> None:
    if _engine is not None:
        await _engine.dispose()
        log.info("Database connection closed.")
