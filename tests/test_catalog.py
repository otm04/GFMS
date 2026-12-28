import httpx
from sqlalchemy.orm import Session

from gfms.catalog import Catalog
from gfms.config import Settings
from gfms.models import Asset


def test_catalog_filters_caches_and_does_not_forward_secret(monkeypatch):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        request = httpx.Request("GET", url)
        if len(calls) == 1:
            return httpx.Response(
                302, headers={"location": "https://static2.finnhub.io/symbols"}, request=request
            )
        base = dict(currency="USD", type="Common Stock", mic="XNAS", description="NVIDIA")
        return httpx.Response(
            200,
            json=[
                dict(base, symbol="NVDA"),
                dict(base, symbol="INVALID/ONE"),
                dict(base, symbol="EUR", currency="EUR"),
                dict(base, symbol="OPTION", type="Option"),
            ],
            request=request,
        )

    monkeypatch.setattr("gfms.catalog.httpx.get", get)
    catalog = Catalog(
        Settings(_env_file=None, market_provider="finnhub", finnhub_api_key="test-secret")
    )
    assert [r["symbol"] for r in catalog.all()] == ["NVDA"]
    assert catalog.all()[0]["symbol"] == "NVDA"
    assert len(calls) == 2
    assert "headers" not in calls[1][1]


def test_discovery_and_asset_validation(system, auth, monkeypatch):
    client, engine, *_ = system
    rows = [{"symbol": "NVDA", "name": "NVIDIA", "currency": "USD", "type": "Common Stock"}]
    monkeypatch.setattr(client.app.state.catalog, "all", lambda: rows)
    assert client.get("/api/markets/search?q=NVDA").status_code == 401
    assert client.get("/api/markets/search?q=nvidia", headers=auth).json()["total"] == 1
    assert client.post("/api/markets/assets/BOGUS", headers=auth).status_code == 404
    for _ in range(2):
        assert client.post("/api/markets/assets/NVDA", headers=auth).status_code == 200
    with Session(engine) as db:
        assert db.get(Asset, "NVDA").name == "NVIDIA"
        db.get(Asset, "NVDA").enabled = False
        db.commit()
    assert client.post("/api/markets/assets/NVDA", headers=auth).status_code == 404
