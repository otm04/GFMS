"""Consistent snapshot backup and restore drill into a new isolated local database."""

import hashlib
import json
import os
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from gfms.config import Settings


def fingerprint(connection):
    result = {}
    tables = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    for (name,) in tables:
        query = sql.SQL(
            "SELECT row_to_json(t)::text FROM {} t ORDER BY row_to_json(t)::text"
        ).format(sql.Identifier("public", name))
        digest = hashlib.sha256()
        count = 0
        for (row,) in connection.execute(query):
            digest.update(row.encode("utf-8") + b"\n")
            count += 1
        result[name] = {"rows": count, "sha256": digest.hexdigest()}
    return result


def main():
    url = make_url(Settings().database_url)
    if url.get_backend_name() != "postgresql" or url.host not in ("localhost", "127.0.0.1"):
        raise SystemExit("This drill only supports the local PostgreSQL database.")
    root = Path(__file__).resolve().parents[1]
    credentials = json.loads(
        (Path(os.environ["LOCALAPPDATA"]) / "GFMS/postgres-credentials.json").read_text()
    )
    binary = Path(os.environ["LOCALAPPDATA"]) / "GFMS/PostgreSQL17/pgsql/bin"
    name = "gfms_restore_" + uuid.uuid4().hex[:12]
    target = root / ".backups" / (name + ".dump")
    target.parent.mkdir(exist_ok=True)
    common = dict(host=url.host, port=url.port or 5432)
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    with psycopg.connect(
        **common, dbname=url.database, user=url.username, password=url.password
    ) as source:
        source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
        expected = fingerprint(source)
        args = [
            str(binary / "pg_dump.exe"),
            "-h",
            url.host,
            "-p",
            str(url.port or 5432),
            "-U",
            url.username,
            "-d",
            url.database,
            "--format=custom",
            "--no-owner",
            "--snapshot",
            snapshot,
            "--file",
            str(target),
        ]
        run = subprocess.run(args, env=env, capture_output=True)
        if run.returncode:
            raise SystemExit("Snapshot backup failed; credentials were not logged.")
    with psycopg.connect(
        **common,
        dbname="postgres",
        user="postgres",
        password=credentials["admin_password"],
        autocommit=True,
    ) as admin:
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(name), sql.Identifier(url.username)
            )
        )
    restore = subprocess.run(
        [
            str(binary / "pg_restore.exe"),
            "-h",
            url.host,
            "-p",
            str(url.port or 5432),
            "-U",
            url.username,
            "-d",
            name,
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--single-transaction",
            str(target),
        ],
        env=env,
        capture_output=True,
    )
    if restore.returncode:
        raise SystemExit("Restore failed. Isolated database retained for inspection: " + name)
    with psycopg.connect(
        **common, dbname=name, user=url.username, password=url.password
    ) as restored:
        actual = fingerprint(restored)
        invalid = restored.execute(
            "SELECT count(*) FROM pg_constraint "
            "WHERE connamespace='public'::regnamespace AND NOT convalidated"
        ).fetchone()[0]
    passed = actual == expected and invalid == 0
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "source_database": url.database,
        "restored_database": name,
        "backup": str(target),
        "passed": passed,
        "tables": actual,
        "unvalidated_constraints": invalid,
        "method": "Consistent exported snapshot; sorted row SHA256 and counts per public table.",
        "note": "Isolated restored database retained. Source data was not modified.",
    }
    (root / "output/restore-verification.json").write_text(json.dumps(report, indent=2))
    print("Restore verification:", "PASS" if passed else "FAIL", "|", len(actual), "tables |", name)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
