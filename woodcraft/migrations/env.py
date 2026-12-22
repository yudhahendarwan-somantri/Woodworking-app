from alembic import context

from woodcraft.db import Base, default_path, open_engine

path = context.config.attributes.get("db_path") or default_path()
with open_engine(path).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
