from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from gfms.analytics import metrics
from gfms.options import OptionInputs, price_options
from tests.conftest import sign_in
from tests.test_engine import order


def test_options_reference_and_parity():
    result = price_options(
        OptionInputs(spot=100, strike=100, days=365, volatility_pct=20, rate_pct=5)
    )
    assert result["call"]["price"] == pytest.approx(10.45058357, abs=1e-7)
    assert result["put"]["price"] == pytest.approx(5.57352602, abs=1e-7)
    assert result["call"]["delta"] == pytest.approx(0.63683065, abs=1e-7)
    assert result["call"]["gamma"] == pytest.approx(0.01876202, abs=1e-7)
    assert result["call"]["delta"] - result["put"]["delta"] == pytest.approx(1)


def test_drawdown_and_sharpe_unavailable():
    rows = [
        SimpleNamespace(total_value=v, day=f"2026-01-0{i}")
        for i, v in enumerate([100, 120, 90, 110], 1)
    ]
    assert metrics(rows)["max_drawdown_pct"] == pytest.approx(25)
    assert metrics(rows)["sharpe"] is None


def test_sharpe_zero_variance_and_missing_days():
    rows = [
        SimpleNamespace(total_value=100, day=(date(2026, 1, 1) + timedelta(days=i)).isoformat())
        for i in range(31)
    ]
    assert "variance" in metrics(rows)["sharpe_reason"]
    rows[-1].day = "2026-02-02"
    assert "Missing" in metrics(rows)["sharpe_reason"]


def test_sharpe_reference():
    rows = [SimpleNamespace(total_value=100, day="2026-01-01")]
    for i in range(1, 31):
        value = rows[-1].total_value * (1.01 if i % 2 else 0.995)
        rows.append(
            SimpleNamespace(
                total_value=value, day=(date(2026, 1, 1) + timedelta(days=i)).isoformat()
            )
        )
    # Mean return .0025; sample stdev .0075 * sqrt(30/29).
    assert metrics(rows)["sharpe"] == pytest.approx(
        (0.0025 / (0.0075 * (30 / 29) ** 0.5)) * 365**0.5
    )


def test_snapshots_are_daily_and_private(system, auth):
    client = system[0]
    assert client.post("/api/analytics/snapshots", headers=auth).status_code == 200
    assert client.post("/api/analytics/snapshots", headers=auth).status_code == 200
    data = client.get("/api/analytics", headers=auth).json()
    assert data["observations"] == 1
    assert data["history"][0]["value"] == "100000.000000"
    assert data["sharpe"] is None
    other = sign_in(client, "analytics@example.com")
    assert client.get("/api/analytics", headers=other).json()["history"] == []


def test_badges_do_not_repeat_xp(system, auth):
    client = system[0]
    order(client, auth)
    a = client.post("/api/challenges/evaluate", headers=auth).json()
    b = client.post("/api/challenges/evaluate", headers=auth).json()
    assert a["xp"] == b["xp"] == 100
    assert a["badges"][0]["earned_at"] is not None
    order(client, auth, "sell-badge", 1, "SELL")
    assert client.post("/api/challenges/evaluate", headers=auth).json()["xp"] == 250


def test_leaderboard_opt_in_and_no_email(system, auth):
    client = system[0]
    assert client.get("/api/leaderboard", headers=auth).json()["items"] == []
    client.post("/api/leaderboard/join", headers=auth)
    client.post("/api/leaderboard/join", headers=auth)
    response = client.get("/api/leaderboard", headers=auth)
    assert len(response.json()["items"]) == 1
    assert "@" not in response.text
    assert response.json()["items"][0]["rank"] is None
    client.delete("/api/leaderboard/join", headers=auth)
    assert client.get("/api/leaderboard", headers=auth).json()["items"] == []


def test_new_endpoints_require_auth_and_options_validate(system, auth):
    client = system[0]
    for path in ["/api/challenges", "/api/analytics", "/api/leaderboard"]:
        assert client.get(path).status_code == 401
    assert (
        client.post(
            "/api/options/calculate",
            headers=auth,
            json={
                "spot": 0,
                "strike": 100,
                "days": 365,
                "volatility_pct": 20,
                "rate_pct": 5,
            },
        ).status_code
        == 422
    )
