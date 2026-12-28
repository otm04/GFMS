from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from gfms.database import transaction
from gfms.market import MarketError
from gfms.models import Account, Asset, CashEntry, LoginSession, Order, Position, Trade, now
from tests.conftest import sign_in


def order(client, auth, key="buy-1", quantity=10, side="BUY", symbol="AAPL"):
    return client.post(
        "/api/orders",
        headers={**auth, "Idempotency-Key": key},
        json={
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
        },
    )


def test_complete_trading_cycle(system, auth):
    client, engine, provider, *_ = system
    assert order(client, auth).json()["status"] == "FILLED"
    provider.prices["AAPL"] = "110"
    p = client.get("/api/portfolio", headers=auth).json()
    assert p["cash_balance"] == "99000.000000"
    assert p["total_value"] == "100100.000000"
    assert p["unrealized_pnl"] == "100.000000"
    assert order(client, auth, "sell-1", 4, "SELL").json()["status"] == "FILLED"
    p = client.get("/api/portfolio", headers=auth).json()
    assert p["cash_balance"] == "99440.000000"
    assert p["realized_pnl"] == "40.000000"
    assert p["holdings"][0]["quantity"] == 6
    assert p["holdings"][0]["average_cost"] == "100.000000"
    with Session(engine) as db:
        assert db.scalar(select(Account.cash)) == db.scalar(select(func.sum(CashEntry.amount)))
    assert len(client.get("/api/trades", headers=auth).json()["items"]) == 2


def test_authentication_and_duplicate_registration(system, auth):
    client = system[0]
    assert client.get("/api/portfolio").status_code == 401
    assert (
        client.get("/api/portfolio", headers={"Authorization": "Bearer wrong"}).status_code == 401
    )
    creds = {"email": "STUDENT@example.com", "password": "correct-horse-battery"}
    assert client.post("/api/auth/register", json=creds).status_code == 409
    creds["password"] = "wrong-password-value"
    assert client.post("/api/auth/login", json=creds).status_code == 401
    assert client.post("/api/auth/logout", headers=auth).status_code == 204
    assert client.get("/api/auth/me", headers=auth).status_code == 401


def test_expired_session(system, auth):
    with transaction(system[1]) as db:
        db.scalar(select(LoginSession)).expires_at = now() - 1
    assert system[0].get("/api/auth/me", headers=auth).status_code == 401


def test_account_isolation(system, auth):
    client = system[0]
    result = order(client, auth).json()
    other = sign_in(client, "other@example.com")
    assert client.get(f"/api/orders/{result['id']}", headers=other).status_code == 404
    assert client.get("/api/orders", headers=other).json()["items"] == []
    assert client.get("/api/trades", headers=other).json()["items"] == []
    assert client.get("/api/portfolio", headers=other).json()["cash_balance"] == "100000.000000"


@pytest.mark.parametrize(
    "quantity,side,code",
    [
        (1001, "BUY", "INSUFFICIENT_FUNDS"),
        (1, "SELL", "INSUFFICIENT_SHARES"),
    ],
)
def test_rejected_orders_have_no_financial_effect(system, auth, quantity, side, code):
    client = system[0]
    result = order(client, auth, quantity=quantity, side=side).json()
    assert result["status"] == "REJECTED"
    assert result["rejection_code"] == code
    assert client.get("/api/portfolio", headers=auth).json()["cash_balance"] == "100000.000000"
    assert len(client.get("/api/account/ledger", headers=auth).json()["items"]) == 1


@pytest.mark.parametrize("quantity", [0, -1, 1.5, True, "10", 1000001])
def test_invalid_quantities(system, auth, quantity):
    assert order(system[0], auth, quantity=quantity).status_code == 422


def test_idempotency(system, auth):
    client = system[0]
    first = order(client, auth).json()
    assert order(client, auth).json() == first
    assert order(client, auth, quantity=11).status_code == 409
    assert len(client.get("/api/trades", headers=auth).json()["items"]) == 1


def test_duplicate_rejection_is_stable(system, auth):
    client = system[0]
    first = order(client, auth, "sell", 1, "SELL").json()
    order(client, auth, "buy", 1)
    assert order(client, auth, "sell", 1, "SELL").json() == first


def test_stale_and_missing_quotes(system, auth, monkeypatch):
    client, _, provider, *_ = system
    order(client, auth)
    original = provider.fetch("AAPL")
    monkeypatch.setattr(
        provider, "fetch", lambda _: replace(original, market_timestamp=now() - 500)
    )
    assert order(client, auth, "stale").json()["rejection_code"] == "STALE_QUOTE"
    p = client.get("/api/portfolio", headers=auth).json()
    assert p["total_value"] is None
    assert p["valuation_complete"] is False
    assert p["holdings"][0]["valuation_warning"] == "STALE_QUOTE"

    def fail(_):
        raise MarketError()

    monkeypatch.setattr(provider, "fetch", fail)
    assert order(client, auth, "missing").json()["rejection_code"] == "MARKET_DATA_UNAVAILABLE"
    assert client.get("/api/portfolio", headers=auth).json()["holdings"][0]["market_value"] is None


def test_concurrent_orders_cannot_overspend(system, auth):
    client = system[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda k: order(client, auth, k, 750).json(), ["a", "b"]))
    assert sorted(r["status"] for r in results) == ["FILLED", "REJECTED"]
    assert client.get("/api/portfolio", headers=auth).json()["cash_balance"] == "25000.000000"


def test_concurrent_duplicate_only_fills_once(system, auth):
    client = system[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: order(client, auth).json(), range(2)))
    assert results[0]["id"] == results[1]["id"]
    assert len(client.get("/api/trades", headers=auth).json()["items"]) == 1


def test_transaction_rolls_back_on_ledger_failure(system, auth):
    client, engine, *_ = system

    def fail_on_ledger(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO cash_ledger"):
            raise RuntimeError("Injected ledger failure")

    event.listen(engine, "before_cursor_execute", fail_on_ledger)
    try:
        with pytest.raises(RuntimeError, match="Injected ledger failure"):
            order(client, auth)
    finally:
        event.remove(engine, "before_cursor_execute", fail_on_ledger)
    with Session(engine) as db:
        assert db.scalar(select(Account.cash)) == 100_000_000_000
        assert db.scalar(select(func.count()).select_from(Trade)) == 0
        assert db.scalar(select(func.count()).select_from(Order)) == 0
        assert db.scalar(select(func.count()).select_from(Position)) == 0


def test_fractional_cost_basis_reconciles_after_closing(system, auth):
    client, _, provider, *_ = system
    provider.prices["AAPL"] = "0.100001"
    order(client, auth, "one", 2)
    provider.prices["AAPL"] = "0.100002"
    order(client, auth, "two", 1)
    for i in range(3):
        order(client, auth, f"sell-{i}", 1, "SELL")
    p = client.get("/api/portfolio", headers=auth).json()
    assert p["holdings"] == []
    assert Decimal(p["cash_balance"]) - Decimal("100000") == Decimal(p["realized_pnl"])


def test_validation_does_not_echo_password(system):
    response = system[0].post("/api/auth/register", json={"email": "invalid", "password": "secret"})
    assert response.status_code == 422
    assert "secret" not in response.text


@pytest.mark.parametrize("symbol", ["BRK-B", "ABC1", "BRK.B"])
def test_catalog_compatible_symbols_can_trade(system, auth, symbol):
    client, engine, provider, *_ = system
    with transaction(engine) as db:
        db.add(Asset(symbol=symbol, name="Test listing"))
    provider.prices[symbol] = "100"
    response = order(client, auth, symbol=symbol)
    assert response.status_code == 200
    assert response.json()["status"] == "FILLED"
