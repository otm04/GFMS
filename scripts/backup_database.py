"""Write a PostgreSQL custom-format backup without placing passwords in command arguments."""

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url

from gfms.config import Settings


def main():
    url = make_url(Settings().database_url)
    if url.get_backend_name() != "postgresql":
        raise SystemExit("This backup helper requires PostgreSQL.")
    bundled = Path(os.environ.get("LOCALAPPDATA", "")) / "GFMS/PostgreSQL17/pgsql/bin/pg_dump.exe"
    executable = shutil.which("pg_dump") or (str(bundled) if bundled.exists() else None)
    if not executable:
        raise SystemExit("pg_dump not found. Install the matching PostgreSQL client tools.")
    directory = Path(__file__).resolve().parents[1] / ".backups"
    directory.mkdir(exist_ok=True)
    target = directory / (
        "gfms-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".dump"
    )
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    result = subprocess.run(
        [
            executable,
            "--host",
            url.host or "localhost",
            "--port",
            str(url.port or 5432),
            "--username",
            url.username or "gfms",
            "--dbname",
            url.database,
            "--format=custom",
            "--no-owner",
            "--file",
            str(target),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit("Backup failed. Check PostgreSQL connectivity and pg_dump version.")
    print("Backup saved:", target)


if __name__ == "__main__":
    main()
