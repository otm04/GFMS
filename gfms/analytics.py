"""Observed daily valuations, not an exchange-close or historical backfill service."""

import math
import statistics
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from gfms.database import transaction
from gfms.models import SCALE, Account, Competition, ValuationSnapshot, now
from gfms.portfolio import portfolio
from gfms.sessions import bounds, completed_session, session_days
from gfms.trading import DomainError, account_query, money


def metrics(rows, provider="demo", as_of=None):
    as_of = now() if as_of is None else as_of
    source_count = len(rows)
    if provider == "finnhub":
        # Only closing-window observations from completed regular sessions enter returns.
        # These are observed valuations, not reconstructed official closing prices.
        eligible = []
        for row in rows:
            limits = bounds(row.day)
            captured = getattr(row, "captured_at", 0)
            if limits and limits[1] <= as_of and limits[1] - 3600 <= captured <= limits[1]:
                eligible.append(row)
        rows = eligible
    rows = sorted(rows, key=lambda row: row.day)

    values = [row.total_value for row in rows]
    peak, drawdown = 0, 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak if peak else 0)
    sharpe, reason = (
        None,
        (
            "At least 31 consecutive trading-session closing-window observations are required."
            if provider == "finnhub"
            else "At least 31 consecutive daily observations are required."
        ),
    )
    window = rows[-31:]
    if len(window) == 31:
        days = [datetime.strptime(row.day, "%Y-%m-%d").date() for row in window]
        expected = session_days(window[0].day, window[-1].day) if provider == "finnhub" else None
        if provider == "finnhub" and [r.day for r in window] != expected:
            reason = "Missing trading sessions in the observation window."
        elif provider == "finnhub" and window[-1].day != completed_session(as_of):
            reason = "Latest completed trading session has no closing-window valuation."
        elif provider != "finnhub" and any((b - a).days != 1 for a, b in zip(days, days[1:])):
            reason = "Missing calendar days in the observation window."
        elif any(r.total_value <= 0 for r in window):
            reason = "Nonpositive portfolio value; Sharpe is undefined."
        else:
            returns = [b.total_value / a.total_value - 1 for a, b in zip(window, window[1:])]
            deviation = statistics.stdev(returns)
            if deviation <= 1e-12:
                reason = "Return variance is zero; Sharpe is undefined."
            else:
                sharpe = (
                    statistics.mean(returns)
                    / deviation
                    * math.sqrt(252 if provider == "finnhub" else 365)
                )
                reason = None
    return {
        "max_drawdown_pct": drawdown * 100 if len(rows) >= 2 else None,
        "sharpe": sharpe,
        "sharpe_reason": reason,
        "observations": len(rows),
        "saved_observations": source_count,
        "annualization_sessions": 252 if provider == "finnhub" else 365,
        "observed_return_pct": (values[-1] / values[0] - 1) * 100 if len(values) >= 2 else None,
    }


def get_rows(db, account_id, provider):
    return list(
        db.scalars(
            select(ValuationSnapshot)
            .where(
                ValuationSnapshot.account_id == account_id, ValuationSnapshot.provider == provider
            )
            .order_by(ValuationSnapshot.day)
        )
    )


def capture(engine, market, settings, user_id, account_id=None):
    timestamp = now()
    result = portfolio(engine, market, settings, user_id, account_id)
    if not result["valuation_complete"]:
        raise DomainError("INCOMPLETE_VALUATION", 409)
    total = int(Decimal(result["total_value"]) * SCALE)
    if total <= 0:
        raise DomainError("NONPOSITIVE_VALUATION", 409)
    day = datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()
    if settings.market_provider == "finnhub":
        limits = bounds(day)
        if not limits or not limits[0] <= timestamp <= limits[1]:
            raise DomainError("OUTSIDE_TRADING_SESSION", 409)
    with transaction(engine) as db:
        account = db.scalar(account_query(user_id, account_id).with_for_update())
        if account.scope.startswith("competition:"):
            competition = db.get(Competition, account.scope.split(":", 1)[1])
            if not competition.starts_at <= now() < competition.ends_at:
                raise DomainError("COMPETITION_CLOSED", 409)
        row = db.get(ValuationSnapshot, (account.id, day, settings.market_provider))
        if row is None:
            row = ValuationSnapshot(
                account_id=account.id, day=day, provider=settings.market_provider
            )
            db.add(row)
        # Preserve the latest valuation when simultaneous requests finish out of order.
        if row.captured_at is None or row.captured_at <= timestamp:
            row.total_value = total
            row.cash = int(Decimal(result["cash_balance"]) * SCALE)
            row.captured_at = timestamp
    return {"day": day, "captured_at": timestamp}


def analytics(engine, settings, user_id):
    with Session(engine) as db:
        account = db.scalar(
            select(Account).where(Account.user_id == user_id, Account.scope == "personal")
        )
        rows = get_rows(db, account.id, settings.market_provider)
        return {
            **metrics(rows, settings.market_provider),
            "provider": settings.market_provider,
            "methodology": (
                "XNYS regular-session calendar including holidays and early closes. "
                "Sharpe and return/drawdown metrics use completed-session observations saved "
                "within the final 60 minutes; latest 30 consecutive session returns, sample "
                "standard deviation, sqrt(252) annualization, 0% risk-free rate. "
                "These are observed valuations, not official synchronized closing prices. "
                "Missing sessions are not filled. The chart also includes intraday observations."
                if settings.market_provider == "finnhub"
                else "Demo: latest daily observations, 30 consecutive returns, sample deviation, "
                "sqrt(365) annualization, 0% risk-free rate. Synthetic data."
            ),
            "history": [
                {
                    "day": r.day,
                    "value": money(r.total_value),
                    "cash": money(r.cash),
                    "captured_at": r.captured_at,
                }
                for r in rows
            ],
        }
