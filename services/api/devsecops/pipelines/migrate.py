"""Apply migrations, then provision the local broker's least-privilege login."""

import os

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine

command.upgrade(Config("alembic.ini"), "head")
for role, variable in (("devsecops_executor", "EXECUTION_DB_PASSWORD"), ("devsecops_ai", "AI_DB_PASSWORD")):
    if password := os.environ.get(variable):
        engine = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
        with engine.begin() as db, db.connection.driver_connection.cursor() as cursor:
            cursor.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
        engine.dispose()
