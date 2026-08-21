"""SQLAlchemy engine, session factory, and FastAPI dependency.

DATABASE_URL must be set in .env, e.g.:
    DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/medicalchatbot
"""

from __future__ import annotations

import os
from collections.abc import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Database configuration must be available before this module captures it.  The
# FastAPI server imports the DB routers before its own client setup runs, so relying
# on server.py to load .env leaves database-backed features silently disabled.
load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "")


def _make_engine():
    if not DATABASE_URL:
        return None
    return create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=os.environ.get("SQL_ECHO", "").lower() in ("1", "true"),
    )


# Engine is created lazily so import never fails when DATABASE_URL is missing.
_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = _make_engine()
    return _engine


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=None)


def get_session() -> Session:
    """Create a new session bound to the current engine."""
    eng = engine()
    if eng is None:
        raise RuntimeError(
            "DATABASE_URL is not set. Add it to .env and restart the server."
        )
    SessionLocal.configure(bind=eng)
    return SessionLocal()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session."""
    db = get_session()
    try:
        yield db
    finally:
        db.close()


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass
