from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from gfms.database import transaction
from gfms.market import MarketError, is_fresh
from gfms.models import (
    SCALE,
    Account,
    Asset,
    CashEntry,
    Competition,
    Order,
    Position,
    Quote,
    Trade,
    User,
    now,
)


class DomainError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def money(units):
    return format(Decimal(units) / SCALE, ".6f")


def account_query(user_id, account_id=None):
    query = select(Account).where(Account.user_id == user_id)
    return (
        query.where(Account.id == account_id)
        if account_id
        else query.where(Account.scope == "personal")
    )


def order_view(order, db):
    trade = db.scalar(select(Trade).where(Trade.order_id == order.id))
    return {
        "id": order.id,
        "symbol": order.symbol,
        "side": order.side,
        "type": order.order_type,
        "trigger_price": money(order.trigger_price) if order.trigger_price else None,
        "quantity": order.quantity,
        "status": order.status,
        "rejection_code": order.rejection_code,
        "created_at": order.created_at,
        "trade_id": trade.id if trade else None,
        "execution_price": money(trade.price) if trade else None,
    }


def previous_order(db, account_id, key, request):
    existing = db.scalar(
        select(Order).where(Order.account_id == account_id, Order.idempotency_key == key)
    )
    if existing:
        trigger = int(request.trigger_price * SCALE) if request.trigger_price else None
        if (
            existing.symbol,
            existing.side,
            existing.quantity,
            existing.order_type,
            existing.trigger_price,
        ) != (request.symbol, request.side, request.quantity, request.type, trigger):
            raise DomainError("IDEMPOTENCY_CONFLICT", 409)
        return order_view(existing, db)
    return None


def check_rules(db, account, symbol):
    if not account or not db.get(User, account.user_id).is_active:
        raise DomainError("ACCOUNT_DISABLED", 403)
    asset = db.get(Asset, symbol)
    if not asset or not asset.enabled:
        raise DomainError("ASSET_NOT_AVAILABLE", 404)
    if account.scope.startswith("competition:"):
        competition = db.get(Competition, account.scope.split(":", 1)[1])
        if not competition or not competition.starts_at <= now() < competition.ends_at:
            raise DomainError("COMPETITION_CLOSED", 409)
        if competition.allowed_symbols and symbol not in competition.allowed_symbols.split(","):
            raise DomainError("COMPETITION_ASSET_RESTRICTED", 403)


def triggered(order, price):
    if order.order_type == "LIMIT":
        return (
            price.units <= order.trigger_price
            if order.side == "BUY"
            else price.units >= order.trigger_price
        )
    if order.order_type == "STOP":
        return price.units <= order.trigger_price
    return True


def fill_order(db, account, order, price):
    position = db.get(Position, (account.id, order.symbol))
    total = price.units * order.quantity
    rejection = None
    if order.side == "BUY" and account.cash < total:
        rejection = "INSUFFICIENT_FUNDS"
    elif order.side == "SELL" and (not position or position.quantity < order.quantity):
        rejection = "INSUFFICIENT_SHARES"
    order.status = "REJECTED" if rejection else "FILLED"
    order.rejection_code = rejection
    if rejection:
        return order_view(order, db)
    quote = Quote(
        symbol=price.symbol,
        price=price.units,
        provider=price.provider,
        market_timestamp=price.market_timestamp,
        fetched_at=price.fetched_at,
    )
    db.add(quote)
    db.flush()
    realized = 0
    if order.side == "BUY":
        if position is None:
            position = Position(
                account_id=account.id, symbol=order.symbol, quantity=0, cost_basis=0
            )
            db.add(position)
        position.quantity += order.quantity
        position.cost_basis += total
        cash_change = -total
    else:
        # Allocate remaining basis proportionately; final sale consumes all rounding residue.
        removed_basis = int(
            (Decimal(position.cost_basis) * order.quantity / position.quantity).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        )
        position.quantity -= order.quantity
        position.cost_basis -= removed_basis
        realized = total - removed_basis
        cash_change = total
    account.cash += cash_change
    trade = Trade(
        order_id=order.id,
        quote_id=quote.id,
        quantity=order.quantity,
        price=price.units,
        realized_pnl=realized,
    )
    db.add(trade)
    db.flush()
    db.add(
        CashEntry(
            account_id=account.id,
            trade_id=trade.id,
            entry_type=order.side,
            amount=cash_change,
        )
    )
    db.flush()
    return order_view(order, db)


def execute_order(engine, market, settings, user_id, key, request, account_id=None):
    with Session(engine) as db:
        account = db.scalar(account_query(user_id, account_id))
        if not account:
            raise DomainError("ACCOUNT_NOT_FOUND", 404)
        existing = previous_order(db, account.id, key, request)
        if existing:
            return existing
        check_rules(db, account, request.symbol)
    try:
        price, quote_error = market.quote(request.symbol), None
    except MarketError as error:
        price, quote_error = None, error.code
    with transaction(engine) as db:
        account = db.scalar(account_query(user_id, account_id).with_for_update())
        existing = previous_order(db, account.id, key, request)
        if existing:
            return existing
        check_rules(db, account, request.symbol)
        if price is not None and hasattr(market, "validate_clock"):
            market.validate_clock(db, account, price)
        fresh = price is not None and is_fresh(
            price,
            settings.quote_max_age_seconds,
            at=market.clock() if hasattr(market, "clock") else None,
        )
        rejection = None
        if request.type == "MARKET":
            rejection = quote_error or (None if fresh else "STALE_QUOTE")
        elif request.side == "SELL":
            position = db.get(Position, (account.id, request.symbol))
            if not position or position.quantity < request.quantity:
                rejection = "INSUFFICIENT_SHARES"
        order = Order(
            account_id=account.id,
            symbol=request.symbol,
            side=request.side,
            quantity=request.quantity,
            idempotency_key=key,
            order_type=request.type,
            trigger_price=int(request.trigger_price * SCALE) if request.trigger_price else None,
            provider=market.provider.name,
            status="REJECTED" if rejection else "OPEN",
            rejection_code=rejection,
        )
        db.add(order)
        db.flush()
        if rejection or not fresh or not triggered(order, price):
            return order_view(order, db)
        return fill_order(db, account, order, price)


def process_open_orders(engine, market, settings, account_id=None):
    with Session(engine) as db:
        query = select(Order.id, Order.account_id).where(
            Order.status == "OPEN", Order.provider == market.provider.name
        )
        if account_id:
            query = query.where(Order.account_id == account_id)
        rows = list(db.execute(query.order_by(Order.created_at, Order.id)))
    processed = 0
    for order_id, owner in rows:
        with Session(engine) as db:
            symbol = db.get(Order, order_id).symbol
        try:
            price = market.quote(symbol)
        except MarketError:
            continue
        if not is_fresh(
            price,
            settings.quote_max_age_seconds,
            at=market.clock() if hasattr(market, "clock") else None,
        ):
            continue
        with transaction(engine) as db:
            account = db.scalar(select(Account).where(Account.id == owner).with_for_update())
            order = db.get(Order, order_id)
            if order.status != "OPEN":
                continue
            if hasattr(market, "validate_clock"):
                try:
                    market.validate_clock(db, account, price)
                except DomainError:
                    continue
            if not is_fresh(
                price,
                settings.quote_max_age_seconds,
                at=market.clock() if hasattr(market, "clock") else None,
            ):
                continue
            try:
                check_rules(db, account, symbol)
            except DomainError as error:
                order.status, order.rejection_code = "REJECTED", error.code
                continue
            if triggered(order, price):
                fill_order(db, account, order, price)
                processed += 1
    return processed


def cancel_order(engine, user_id, order_id):
    with transaction(engine) as db:
        row = db.get(Order, order_id)
        if not row:
            raise DomainError("ORDER_NOT_FOUND", 404)
        account = db.scalar(account_query(user_id, row.account_id).with_for_update())
        if not account:
            raise DomainError("ORDER_NOT_FOUND", 404)
        db.refresh(row)
        if row.status == "OPEN":
            row.status = "CANCELLED"
        elif row.status != "CANCELLED":
            raise DomainError("ORDER_NOT_OPEN", 409)
        return order_view(row, db)
