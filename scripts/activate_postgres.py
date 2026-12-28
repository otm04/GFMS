"""Run with GFMS stopped: snapshot SQLite, migrate, reconcile, then switch .env."""

import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from dotenv import set_key

from scripts.migrate_sqlite import migrate


def main():
    root = Path(__file__).resolve().parents[1]
    credentials = json.loads(
        (Path(os.environ["LOCALAPPDATA"]) / "GFMS" / "postgres-credentials.json").read_text(
            encoding="utf-8"
        )
    )
    target = (
        f"postgresql+psycopg://gfms:{credentials['app_password']}"
        f"@127.0.0.1:{credentials['port']}/gfms"
    )
    backups = root / ".tmp" / "database-backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot = backups / f"sqlite-before-postgres-{stamp}.db"
    with sqlite3.connect(f"file:{(root / 'gfms.db').as_posix()}?mode=ro", uri=True) as src:
        with sqlite3.connect(snapshot) as dst:
            src.backup(dst)
    os.environ["DATABASE_URL"] = target
    config = Config(str(root / "alembic.ini"))
    command.upgrade(config, "head")
    migrate(snapshot)
    command.check(config)
    env_file = root / ".env"
    if env_file.exists():
        shutil.copy2(env_file, backups / f"env-before-postgres-{stamp}.txt")
    else:
        shutil.copy2(root / ".env.example", env_file)
    set_key(env_file, "DATABASE_URL", target)
    print("GFMS now configured for PostgreSQL. SQLite source and backup preserved.")


if __name__ == "__main__":
    main()
