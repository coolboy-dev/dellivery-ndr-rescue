"""Apply the numbered SQL files once, from the repository root."""
import os
from pathlib import Path

import psycopg


def migrate(dsn):
    with psycopg.connect(dsn) as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('ndr_migrations'))")
        db.execute("CREATE TABLE IF NOT EXISTS schema_versions (name text PRIMARY KEY)")
        done = {row[0] for row in db.execute("SELECT name FROM schema_versions")}
        for file in sorted(Path(__file__).parent.parent.glob("migrations/*.sql")):
            if file.name not in done:
                db.execute(file.read_text())
                db.execute("INSERT INTO schema_versions VALUES (%s)", (file.name,))


if __name__ == "__main__":
    migrate(os.environ["DATABASE_URL"])
