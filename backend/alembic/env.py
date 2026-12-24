from alembic import context

from app.core.config import DatabaseSettings
from app.core.database import Base, database_engine
from app.models import competition, cricket, engagement, external_cricket, intelligence  # Register tables with Base.metadata.
from app.models.user import User  # Register the model with Base.metadata.

config = context.config


def run_migrations() -> None:
    if context.is_offline_mode():
        context.configure(
            dialect_name="postgresql",
            target_metadata=Base.metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    connection = config.attributes.get("connection")
    if connection is not None:
        migrate(connection)
        return

    engine = database_engine(DatabaseSettings().database_url)
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()


def migrate(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


run_migrations()
