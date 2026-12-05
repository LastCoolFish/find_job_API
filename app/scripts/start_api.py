import argparse
import asyncio
import os
import sys

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from app.db.engine import engine
from app.db.models import BaseModel
from app.recommendations.tfidf import ARTIFACT_PATH
from app.scripts.retraining_tfidf import retrain


def prepare_database(connection: Connection) -> None:
    # Serialize schema setup if two API containers start against the same database.
    connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('find_job_api.schema'))"))
    config = Config("alembic.ini")

    if not inspect(connection).get_table_names():
        BaseModel.metadata.create_all(connection)
        revisions = ScriptDirectory.from_config(config)
        MigrationContext.configure(connection).stamp(revisions, "head")
    else:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


async def prepare_api(*, migrate: bool) -> None:
    try:
        if migrate:
            async with engine.begin() as connection:
                await connection.run_sync(prepare_database)

        if not ARTIFACT_PATH.is_file() or ARTIFACT_PATH.stat().st_size == 0:
            await retrain(ARTIFACT_PATH, allow_empty=True)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare and start Find Job API.")
    parser.add_argument("--migrate", action="store_true", help="Prepare the database schema first.")
    args = parser.parse_args()

    asyncio.run(prepare_api(migrate=args.migrate))
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
