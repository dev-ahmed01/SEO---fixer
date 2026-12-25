"""Alembic migration environment uses explicit DATABASE_URL."""
import os
from alembic import context
from sqlalchemy import engine_from_config, pool
from seo_fixer_service.db import Base
from seo_fixer_service import models  # noqa: F401
config = context.config
target_metadata = Base.metadata

def run_migrations_offline():
    context.configure(url=os.environ["DATABASE_URL"], target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online():
    engine = engine_from_config(
        {"sqlalchemy.url": os.environ["DATABASE_URL"]},
        prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
