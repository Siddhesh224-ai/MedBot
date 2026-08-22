"""Alembic env.py — reads DATABASE_URL from environment."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Make sure the project package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from alembic import context
from sqlalchemy import engine_from_config, pool

# Import Base so Alembic can autogenerate against the current models
from medbot.db.database import Base
import medbot.db.models  # noqa: F401 — registers all ORM models with Base

# Alembic config object
config = context.config

# Override sqlalchemy.url from environment (never hardcode)
database_url = os.environ.get("DATABASE_URL", "")
if not database_url:
    raise RuntimeError(
        "DATABASE_URL is not set. Add it to .env before running Alembic.\n"
        "Example: DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/medicalchatbot"
    )
config.set_main_option("sqlalchemy.url", database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
