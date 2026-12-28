from types import SimpleNamespace

import httpx

from gfms.market_status import MarketStatus
from gfms.trading import process_open_orders
from tests.test_architecture import order


def test_learning_progress_and_award_once(system, auth):
    client, engine, provider, settings, market = system
    for symbol in ("AAPL", "MSFT", "GOOGL"):
        assert order(client, auth, symbol, symbol=symbol).status_code == 200

    def badges():
        data = client.post("/api/challenges/evaluate", headers=auth).json()
        return data, {b["code"]: b for b in data["badges"]}

    data, b = badges()
    assert b["diversification"]["earned_at"]
    assert b["diversification"]["progress"] == 3
    assert b["limit_execution"]["progress"] == 0
    assert b["limit_execution"]["lesson"]
    order(client, auth, "limit-lesson", type="LIMIT", trigger_price="90")
    assert badges()[1]["limit_execution"]["earned_at"] is None
    provider.prices = {**provider.prices, "AAPL": "89"}
    process_open_orders(engine, market, settings)
    data, b = badges()
    assert b["limit_execution"]["earned_at"]
    assert badges()[0]["xp"] == data["xp"] == 500


def test_market_status_caches_and_falls_back(monkeypatch):
    settings = SimpleNamespace(market_provider="finnhub", finnhub_api_key="test")
    calls = []

    def get(*args, **kwargs):
        calls.append(1)
        return httpx.Response(
            200, json={"isOpen": False}, request=httpx.Request("GET", "https://example.com")
        )

    monkeypatch.setattr(httpx, "get", get)
    status = MarketStatus(settings)
    assert status.get()["state"] == "closed"
    assert status.get()["state"] == "closed"
    assert len(calls) == 1
    monkeypatch.setattr(
        httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(httpx.ConnectError("offline"))
    )
    assert MarketStatus(settings).get()["state"] == "unknown"


def test_status_requires_auth(system, auth):
    client = system[0]
    assert client.get("/api/market-status").status_code == 401
    assert client.get("/api/market-status", headers=auth).json()["state"] == "simulation"

