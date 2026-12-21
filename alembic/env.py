from logging.config import fileConfig
import sys
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context

# 1. Make sure Python can find the 'app' package when running from root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 2. Load our .env settings and models
from app.config import settings
from app.database import Base
from app import models  # noqa: F401 — ensures models are registered

# 3. Alembic Config object
config = context.config

# 4. Inject the database URL from .env into Alembic's config
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

# 5. Setup logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 6. Point Alembic at our models' metadata for autogenerate
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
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
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()