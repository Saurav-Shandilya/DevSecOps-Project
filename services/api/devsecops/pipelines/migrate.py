"""Apply migrations, then provision the local broker's least-privilege login."""

import os

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine

command.upgrade(Config("alembic.ini"), "head")
if password := os.environ.get("EXECUTION_DB_PASSWORD"):
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
    with engine.begin() as db, db.connection.driver_connection.cursor() as cursor:
        cursor.execute(sql.SQL("ALTER ROLE devsecops_executor LOGIN PASSWORD {}").format(sql.Literal(password)))
