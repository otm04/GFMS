import os
import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from gfms.database import make_engine
from gfms.models import Asset


def test_migration_builds_schema_and_seeds_assets(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.upgrade(config, "head")  # Re-running initialization must be harmless.
    command.check(config)
    engine = make_engine(url)
    with Session(engine) as db:
        assert list(db.scalars(select(Asset.symbol).order_by(Asset.symbol))) == [
            "AAPL",
            "GOOGL",
            "MSFT",
        ]
    engine.dispose()

    command.downgrade(config, "base")
    engine = make_engine(url)
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


def test_migration_preserves_existing_ledger(tmp_path, monkeypatch):
    postgres = os.environ.get("GFMS_TEST_POSTGRES_URL")
    schema = "migration_test_" + uuid.uuid4().hex
    admin = None
    url = f"sqlite:///{tmp_path / 'populated.db'}"
    if postgres:
        admin = make_engine(postgres)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        url = (
            make_url(postgres)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
    monkeypatch.setenv("DATABASE_URL", url)
    engine = make_engine(url)
    try:
        config = Config("alembic.ini")
        command.upgrade(config, "9a55c4930379")
        with engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO users(id,email,password_hash,created_at) "
                    "VALUES ('u','fixture@example.com','fixture',1)"
                )
            )
            db.execute(
                text(
                    "INSERT INTO accounts(id,user_id,currency,cash) "
                    "VALUES ('a','u','USD',123000000)"
                )
            )
            db.execute(
                text(
                    "INSERT INTO cash_ledger(id,account_id,entry_type,amount,created_at) "
                    "VALUES ('l','a','INITIAL_FUNDING',123000000,1)"
                )
            )
        command.upgrade(config, "head")
        command.check(config)
        with engine.connect() as db:
            assert db.execute(text("SELECT cash,scope FROM accounts WHERE id='a'")).one() == (
                123000000,
                "personal",
            )
            assert (
                db.execute(text("SELECT amount FROM cash_ledger WHERE id='l'")).scalar()
                == 123000000
            )
            assert not db.execute(text("SELECT is_admin FROM users WHERE id='u'")).scalar()
            assert db.execute(text("SELECT is_active FROM users WHERE id='u'")).scalar()
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            admin.dispose()
