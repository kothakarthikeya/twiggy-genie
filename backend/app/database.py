"""SQLAlchemy 2 database engine, base class, and FastAPI session dependency."""

from collections.abc import Generator
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import JSON, Engine, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# Uses native JSONB in PostgreSQL and falls back to JSON for SQLite unit tests.
JSONBType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy ORM models."""


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create the SQLAlchemy engine lazily on first database use."""
    return create_engine(
        settings.database_url,
        echo=settings.debug,
        pool_pre_ping=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Create the sessionmaker lazily on first database use."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per FastAPI request and always close it."""
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()
