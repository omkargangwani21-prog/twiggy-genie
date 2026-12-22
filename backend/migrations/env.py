from alembic import context

from backend.app.db import make_engine, metadata
from backend.app import web_tables


def run_migrations(connection):
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if context.is_offline_mode():
    raise RuntimeError("Run migrations against the target database directly.")
if connection is not None:
    run_migrations(connection)
else:
    with make_engine().connect() as connection:
        run_migrations(connection)
