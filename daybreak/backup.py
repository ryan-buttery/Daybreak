"""Private SQLite snapshots. Stop the service before restoring."""

import argparse
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from shutil import copyfileobj


def copy_database(source, destination):
    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db,
        closing(sqlite3.connect(destination)) as target,
    ):
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database integrity check failed")
        for table in ("settings", "devices", "routines", "runs"):
            db.execute(f"SELECT 1 FROM {table} LIMIT 1")
        db.backup(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--restore", action="store_true", help="Replace the database from stdin"
    )
    options = parser.parse_args()
    db = Path(os.getenv("DAYBREAK_DATA", "data")) / "daybreak.db"
    with tempfile.TemporaryDirectory() as work:
        snapshot = Path(work) / "backup.db"
        if options.restore:
            if sys.stdin.isatty():
                sys.exit("Supply a Daybreak snapshot on stdin.")
            with snapshot.open("wb") as stream:
                copyfileobj(sys.stdin.buffer, stream)
            copy_database(snapshot, db)
        else:
            if sys.stdout.isatty():
                sys.exit("Redirect the backup to a private file.")
            copy_database(db, snapshot)
            with snapshot.open("rb") as stream:
                copyfileobj(stream, sys.stdout.buffer)


if __name__ == "__main__":
    main()
