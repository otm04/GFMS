import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from gfms.config import Settings
from gfms.database import make_engine, transaction
from gfms.main import create_app
from gfms.market import DemoProvider, MarketData
from gfms.models import Asset, Base


@pytest.fixture
def system(tmp_path):
    postgres_url = os.environ.get("GFMS_TEST_POSTGRES_URL")
    test_schema = "gfms_test_" + uuid.uuid4().hex
    admin_engine = None
    database_url = f"sqlite:///{tmp_path / 'test.db'}"
    if postgres_url:
        admin_engine = make_engine(postgres_url)
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{test_schema}"'))
        database_url = (
            make_url(postgres_url)
            .update_query_dict({"options": f"-csearch_path={test_schema}"})
            .render_as_string(hide_password=False)
        )
    settings = Settings(
        _env_file=None,
        background_jobs=False,
        database_url=database_url,
        market_provider="demo",
        quote_cache_seconds=0,
    )
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with transaction(engine) as db:
        db.add_all([Asset(symbol=s, name=s) for s in DemoProvider.prices])
    provider = DemoProvider()
    provider.prices = dict(provider.prices)
    market = MarketData(provider, 0)
    app = create_app(settings, engine, market)
    with TestClient(app) as client:
        yield client, engine, provider, settings, market
    engine.dispose()
    if admin_engine:
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{test_schema}" CASCADE'))
        admin_engine.dispose()


def sign_in(client, email="student@example.com"):
    credentials = {"email": email, "password": "correct-horse-battery"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    response = client.post("/api/auth/login", json=credentials)
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.fixture
def auth(system):
    return sign_in(system[0])
