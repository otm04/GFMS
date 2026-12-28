from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from gfms.database import transaction
from gfms.models import Account, AdminAudit, User, now
from gfms.trading import process_open_orders
from tests.conftest import sign_in


def promote(engine, client, auth):
    user_id = client.get("/api/auth/me", headers=auth).json()["id"]
    with transaction(engine) as db:
        db.get(User, user_id).is_admin = True
    return user_id


def order(client, auth, key, **changes):
    return client.post(
        "/api/orders",
        headers={**auth, "Idempotency-Key": key},
        json={"symbol": "AAPL", "side": "BUY", "quantity": 1, **changes},
    )


def test_conditional_order_lifecycle(system, auth):
    client, engine, provider, settings, market = system
    response = order(client, auth, "limit", type="LIMIT", trigger_price="90")
    assert response.json()["status"] == "OPEN"
    assert client.get("/api/portfolio", headers=auth).json()["holdings"] == []
    assert order(client, auth, "limit", type="LIMIT", trigger_price="91").status_code == 409
    assert process_open_orders(engine, market, settings) == 0
    provider.prices["AAPL"] = "89"
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: process_open_orders(engine, market, settings), range(2)))
    result = client.get("/api/portfolio", headers=auth).json()
    assert result["holdings"][0]["quantity"] == 1
    assert Decimal(result["cash_balance"]) == Decimal("99911")
    stop = order(client, auth, "stop", side="SELL", type="STOP", trigger_price="80").json()
    assert stop["status"] == "OPEN"
    provider.prices["AAPL"] = "79"
    assert process_open_orders(engine, market, settings) == 1
    assert client.get("/api/portfolio", headers=auth).json()["holdings"] == []


def test_cancel_is_private_and_no_fill(system, auth):
    client, engine, provider, settings, market = system
    row = order(client, auth, "cancel", type="LIMIT", trigger_price="10").json()
    other = sign_in(client, "other@example.com")
    path = f"/api/orders/{row['id']}/cancel"
    assert client.post(path, headers=other).status_code == 404
    assert client.post(path, headers=auth).json()["status"] == "CANCELLED"
    assert client.post(path, headers=auth).json()["status"] == "CANCELLED"
    provider.prices["AAPL"] = "9"
    assert process_open_orders(engine, market, settings) == 0
    assert order(client, auth, "stop-buy", type="STOP", trigger_price="100").status_code == 422


def test_admin_permissions_and_disable(system, auth):
    client, engine, *_ = system
    assert client.get("/api/admin/users", headers=auth).status_code == 403
    actor = promote(engine, client, auth)
    other = sign_in(client, "participant@example.com")
    target = client.get("/api/auth/me", headers=other).json()["id"]
    assert (
        client.patch(f"/api/admin/users/{actor}", headers=auth, json={"active": False}).status_code
        == 409
    )
    assert (
        client.patch(f"/api/admin/users/{target}", headers=auth, json={"active": False}).status_code
        == 200
    )
    assert client.get("/api/portfolio", headers=other).status_code == 403
    assert (
        client.patch("/api/admin/assets/AAPL", headers=auth, json={"active": False}).status_code
        == 200
    )
    assert order(client, auth, "disabled").status_code == 404
    with Session(engine) as db:
        assert len(list(db.scalars(select(AdminAudit)))) == 2


def test_competition_balance_rules_and_privacy(system, auth):
    client, engine, *_ = system
    promote(engine, client, auth)
    result = client.post(
        "/api/admin/competitions",
        headers=auth,
        json={
            "name": "Seminar",
            "initial_cash": "1000",
            "allowed_symbols": ["AAPL"],
            "starts_at": now() - 60,
            "ends_at": now() + 3600,
        },
    )
    assert result.status_code == 200, result.text
    cid = result.json()["id"]
    join = client.post(f"/api/competitions/{cid}/join", headers=auth).json()
    account_id = join["account_id"]
    assert client.post(f"/api/competitions/{cid}/join", headers=auth).json() == join
    path = f"/api/workspaces/{account_id}"
    assert (
        client.post(
            path + "/orders",
            headers={**auth, "Idempotency-Key": "one"},
            json={"symbol": "AAPL", "side": "BUY", "quantity": 2},
        ).json()["status"]
        == "FILLED"
    )
    assert (
        client.post(
            path + "/orders",
            headers={**auth, "Idempotency-Key": "two"},
            json={"symbol": "MSFT", "side": "BUY", "quantity": 1},
        ).status_code
        == 403
    )
    assert Decimal(client.get(path, headers=auth).json()["cash_balance"]) == 800
    assert Decimal(client.get("/api/portfolio", headers=auth).json()["cash_balance"]) == 100000
    other = sign_in(client, "competitor@example.com")
    assert client.get(path, headers=other).status_code == 404
    assert (
        client.get(f"/api/competitions/{cid}/leaderboard", headers=auth).json()[0]["rank"] is None
    )


def test_replay_no_future_quotes_and_isolated_balances(system, auth):
    client, engine, *_ = system
    promote(engine, client, auth)
    stamp = now() - 86400
    dataset = {
        "name": "Fixture",
        "source": "Synthetic test fixture",
        "points": [
            {"symbol": "AAPL", "timestamp": stamp, "price": "100"},
            {"symbol": "MSFT", "timestamp": stamp + 60, "price": "50"},
            {"symbol": "AAPL", "timestamp": stamp + 60, "price": "80"},
        ],
    }
    result = client.post("/api/admin/replay/datasets", headers=auth, json=dataset)
    assert result.status_code == 200, result.text
    run = client.post(f"/api/replay/datasets/{result.json()['id']}/runs", headers=auth).json()
    path = f"/api/workspaces/{run['account_id']}"
    assert (
        client.post(
            path + "/orders",
            headers={**auth, "Idempotency-Key": "future"},
            json={"symbol": "MSFT", "side": "BUY", "quantity": 1},
        ).json()["status"]
        == "REJECTED"
    )
    assert (
        client.post(
            path + "/orders",
            headers={**auth, "Idempotency-Key": "limit"},
            json={
                "symbol": "AAPL",
                "side": "BUY",
                "quantity": 1,
                "type": "LIMIT",
                "trigger_price": "90",
            },
        ).json()["status"]
        == "OPEN"
    )
    assert client.post(path + "/advance", headers=auth).json()["clock"] == stamp + 60
    workspace = client.get(path, headers=auth).json()
    assert Decimal(workspace["cash_balance"]) == 99920
    assert workspace["holdings"][0]["delta_shares"] == 1
    assert workspace["market_provider"] == "replay"
    assert client.get("/api/portfolio", headers=auth).json()["holdings"] == []
    assert client.post(path + "/advance", headers=auth).status_code == 409
    other = sign_in(client, "replayer@example.com")
    assert client.post(path + "/advance", headers=other).status_code == 404


def test_websocket_authentication_and_private_payload(system, auth):
    client = system[0]
    with client.websocket_connect("/api/live") as socket:
        socket.send_json({"token": auth["Authorization"].split()[1]})
        result = socket.receive_json()
        assert result["type"] == "update"
        assert result["orders"] == []
        assert Decimal(result["portfolio"]["cash_balance"]) == 100000
    with client.websocket_connect("/api/live") as socket:
        socket.send_json({"token": "invalid"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/live", headers={"origin": "https://foreign.example"}):
            pass


def test_conditional_orders_recheck_funds(system, auth):
    client, engine, provider, settings, market = system
    order(client, auth, "large1", quantity=1000, type="LIMIT", trigger_price="90")
    order(client, auth, "large2", quantity=1000, type="LIMIT", trigger_price="90")
    provider.prices["AAPL"] = "90"
    process_open_orders(engine, market, settings)
    statuses = [o["status"] for o in client.get("/api/orders", headers=auth).json()["items"]]
    assert sorted(statuses) == ["FILLED", "REJECTED"]
    with Session(engine) as db:
        assert db.scalar(select(Account.cash)) == 10000 * 1000000
