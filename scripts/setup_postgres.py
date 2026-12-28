"""Initialize a private, loopback-only PostgreSQL cluster for local GFMS development."""

import json
import os
import secrets
import subprocess
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(os.environ["LOCALAPPDATA"]) / "GFMS"
BIN = ROOT / "PostgreSQL17" / "pgsql" / "bin"
DATA = ROOT / "postgres-data"
CREDENTIALS = ROOT / "postgres-credentials.json"


def command(*args):
    subprocess.run(
        [str(a) for a in args],
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def setup():
    ROOT.mkdir(exist_ok=True)
    if not CREDENTIALS.exists():
        CREDENTIALS.write_text(
            json.dumps(
                {
                    "admin_password": secrets.token_urlsafe(36),
                    "app_password": secrets.token_urlsafe(36),
                    "port": 5432,
                }
            ),
            encoding="utf-8",
        )
        username = subprocess.check_output(["whoami"], text=True).strip()
        command("icacls", CREDENTIALS, "/inheritance:r", "/grant:r", f"{username}:F")
    credentials = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    if not (DATA / "PG_VERSION").exists():
        password_file = ROOT / "initdb-password.txt"
        try:
            password_file.write_text(credentials["admin_password"], encoding="utf-8")
            username = subprocess.check_output(["whoami"], text=True).strip()
            command("icacls", password_file, "/inheritance:r", "/grant:r", f"{username}:F")
            command(
                BIN / "initdb.exe",
                "-D",
                DATA,
                "-U",
                "postgres",
                "-E",
                "UTF8",
                "--locale=C",
                "--auth=scram-sha-256",
                f"--pwfile={password_file}",
            )
        finally:
            password_file.unlink(missing_ok=True)
        with (DATA / "postgresql.conf").open("a", encoding="utf-8") as stream:
            stream.write("\n# GFMS local development\nlisten_addresses = '127.0.0.1'\n")
            stream.write(f"port = {credentials['port']}\n")
    status = subprocess.run(
        [str(BIN / "pg_ctl.exe"), "-D", str(DATA), "status"],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if status.returncode:
        command(BIN / "pg_ctl.exe", "-D", DATA, "-l", ROOT / "postgres.log", "-w", "start")
    with psycopg.connect(
        host="127.0.0.1",
        port=credentials["port"],
        user="postgres",
        password=credentials["admin_password"],
        dbname="postgres",
        autocommit=True,
    ) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='gfms'").fetchone():
            db.execute(
                sql.SQL(
                    "CREATE ROLE gfms LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                ).format(sql.Literal(credentials["app_password"]))
            )
        for name in ["gfms", "gfms_test"]:
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
                db.execute(sql.SQL("CREATE DATABASE {} OWNER gfms").format(sql.Identifier(name)))
    print("PostgreSQL ready on 127.0.0.1:5432. App and test databases created.")
    print("Private credentials saved outside the project; no passwords printed.")


if __name__ == "__main__":
    setup()
