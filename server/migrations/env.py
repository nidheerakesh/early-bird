from alembic import context
from sqlalchemy import create_engine

from app.config import get_settings
from app.models import Base


def run() -> None:
    settings = get_settings()
    url = settings.migration_database_url or settings.database_url
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
