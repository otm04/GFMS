from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from gfms.analytics import metrics
from gfms.competition_results import competition_results
from gfms.database import transaction
from gfms.models import Account, Competition, CompetitionFinal, ValuationSnapshot
from gfms.sessions import bounds, session_days


def ts(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def session_rows():
    days = session_days("2026-05-01", "2026-07-01")[:31]
    value = 100.0
    rows = []
    for i, day in enumerate(days):
        if i:
            value *= 1.01 if i % 2 else 0.995
        rows.append(SimpleNamespace(day=day, total_value=value, captured_at=bounds(day)[1] - 60))
    return rows


def test_sharpe_uses_sessions_and_252():
    rows = session_rows()
    result = metrics(rows, "finnhub", bounds(rows[-1].day)[1])
    assert result["sharpe"] == pytest.approx((0.0025 / (0.0075 * (30 / 29) ** 0.5)) * 252**0.5)
    assert result["observations"] == 31
    assert bounds("2026-05-25") is None  # Memorial Day
    assert bounds("2026-11-27")[1] - bounds("2026-11-27")[0] == 3.5 * 3600


def test_missing_session_and_intraday_not_fabricated():
    rows = session_rows()
    rows.append(
        SimpleNamespace(day="2026-07-01", total_value=120, captured_at=bounds("2026-07-01")[1] - 60)
    )
    assert "Missing trading" in metrics(rows, "finnhub", bounds("2026-07-01")[1])["sharpe_reason"]
    rows = session_rows()
    rows[-1].captured_at = bounds(rows[-1].day)[0]
    assert metrics(rows, "finnhub", bounds(rows[-1].day)[1])["sharpe"] is None


def test_freeze_concurrent_idempotent_and_cutoff(system, auth, monkeypatch):
    client, engine, _, settings, _ = system
    user_id = client.get("/api/auth/me", headers=auth).json()["id"]
    cutoff = ts("2026-02-01")
    with transaction(engine) as db:
        c = Competition(
            name="Frozen",
            initial_cash=1000000,
            starts_at=ts("2026-01-01"),
            ends_at=cutoff,
            created_by=user_id,
        )
        db.add(c)
        db.flush()
        cid = c.id
        a = Account(user_id=user_id, scope="competition:" + cid, cash=1000000)
        db.add(a)
        db.flush()
        aid = a.id
        for i in range(31):
            day = f"2026-01-{i + 1:02d}"
            db.add(
                ValuationSnapshot(
                    account_id=aid,
                    day=day,
                    provider="demo",
                    total_value=1000000 + i * 1000,
                    cash=1000000,
                    captured_at=ts(day) + 43200,
                )
            )
        db.add(
            ValuationSnapshot(
                account_id=aid,
                day="2026-02-03",
                provider="demo",
                total_value=1,
                cash=1,
                captured_at=cutoff + 86400,
            )
        )
    monkeypatch.setattr("gfms.competition_results.now", lambda: cutoff + 10)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: competition_results(engine, settings, cid, user_id), range(2))
        )
    assert results[0] == results[1]
    assert results[0][0]["final"]
    assert results[0][0]["observations"] == 31
    assert results[0][0]["rank"] == 1
    assert results[0][0]["sharpe"] is not None
    with transaction(engine) as db:
        row = db.get(ValuationSnapshot, (aid, "2026-01-31", "demo"))
        row.total_value = 1
    assert competition_results(engine, settings, cid, user_id) == results[0]
    with Session(engine) as db:
        assert len(list(db.scalars(select(CompetitionFinal)))) == 1
