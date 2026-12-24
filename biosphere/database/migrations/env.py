"""Entorno de Alembic. La URL llega por entorno para no guardar credenciales en el repositorio."""

import os

from alembic import context
from biosphere.database.schema import Base
from sqlalchemy import create_engine

with create_engine(os.environ["BIOSPHERE_DATABASE_URL"]).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
