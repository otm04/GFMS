from decimal import Decimal

from sqlalchemy import func, select

from gfms.database import transaction
from gfms.market import MarketError, is_fresh
from gfms.models import Order, Position, Trade
from gfms.trading import DomainError, account_query, money


def portfolio(engine, market, settings, user_id, account_id=None):
    # Capture a consistent account/position snapshot under the same lock as execution.
    # Release it before provider calls, so slow networking cannot block trades.
    with transaction(engine) as db:
        account = db.scalar(account_query(user_id, account_id).with_for_update())
        if not account:
            raise DomainError("ACCOUNT_NOT_FOUND", 404)
        cash = account.cash
        positions = list(
            db.scalars(
                select(Position).where(Position.account_id == account.id, Position.quantity > 0)
            )
        )
        snapshots = [(p.symbol, p.quantity, p.cost_basis) for p in positions]
        realized = db.scalar(
            select(func.coalesce(func.sum(Trade.realized_pnl), 0))
            .join(Order, Trade.order_id == Order.id)
            .where(Order.account_id == account.id)
        )

    holdings, total, unrealized, complete = [], cash, 0, True
    for symbol, quantity, basis in snapshots:
        price, problem = None, None
        try:
            price = market.quote(symbol)
            if not is_fresh(
                price,
                settings.quote_max_age_seconds,
                at=market.clock() if hasattr(market, "clock") else None,
            ):
                problem = "STALE_QUOTE"
        except MarketError as error:
            problem = error.code
        value = price.units * quantity if price else None
        if problem:
            complete = False
        else:
            total += value
            unrealized += value - basis
        holdings.append(
            {
                "symbol": symbol,
                "quantity": quantity,
                "delta_shares": quantity,
                "gamma": 0,
                "cost_basis": money(basis),
                "average_cost": money(Decimal(basis) / quantity),
                "price": money(price.units) if price else None,
                "market_value": money(value) if value is not None else None,
                "unrealized_pnl": money(value - basis) if value is not None else None,
                "market_timestamp": price.market_timestamp if price else None,
                "valuation_warning": problem,
            }
        )
    return {
        "currency": "USD",
        "cash_balance": money(cash),
        "holdings": holdings,
        "total_value": money(total) if complete else None,
        "unrealized_pnl": money(unrealized) if complete else None,
        "realized_pnl": money(realized),
        "valuation_complete": complete,
        "market_provider": market.provider.name,
    }
