"""Copy an offline SQLite snapshot to an empty, migrated PostgreSQL database.

Run with the API stopped. The source stays intact; inserts commit atomically.
Existing login sessions are deliberately not copied. Credentials are never printed.
"""

import argparse
from pathlib import Path

from sqlalchemy import func, select

from gfms.config import Settings
from gfms.database import make_engine
from gfms.models import Base


def migrate(source_path: Path):
    if not source_path.is_file():
        raise ValueError("Source snapshot does not exist")
    settings = Settings()
    if not settings.database_url.startswith("postgresql"):
        raise ValueError("Target DATABASE_URL must be PostgreSQL")
    source = make_engine(f"sqlite:///{source_path.resolve().as_posix()}")
    target = make_engine(settings.database_url)
    counts = {}
    try:
        with source.connect() as src, target.begin() as dst:
            for table in Base.metadata.sorted_tables:
                if table.name == "sessions":
                    continue
                if table.name != "assets" and dst.scalar(select(func.count()).select_from(table)):
                    raise ValueError(f"Target {table.name} is not empty; refusing to overwrite")
                rows = [dict(row) for row in src.execute(select(table)).mappings()]
                if table.name == "assets":
                    existing = {
                        row["symbol"]: dict(row) for row in dst.execute(select(table)).mappings()
                    }
                    for row in rows:
                        if row["symbol"] in existing:
                            if row != existing[row["symbol"]]:
                                raise ValueError("Seed asset differs from source; resolve manually")
                        else:
                            dst.execute(table.insert(), row)
                elif rows:
                    dst.execute(table.insert(), rows)
                counts[table.name] = len(rows)
            accounts = Base.metadata.tables["accounts"]
            ledger = Base.metadata.tables["cash_ledger"]
            for account in dst.execute(select(accounts)).mappings():
                balance = dst.scalar(
                    select(func.sum(ledger.c.amount)).where(ledger.c.account_id == account["id"])
                )
                if balance != account["cash"]:
                    raise ValueError("Cash ledger does not reconcile; rolling back migration")
    finally:
        source.dispose()
        target.dispose()
    print("Migration complete. Copied record counts:", counts)
    print("Cash ledger reconciled. Existing users must sign in again.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    migrate(parser.parse_args().source)
