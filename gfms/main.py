import csv
import io
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gfms.administration import register_administration
from gfms.catalog import register_catalog
from gfms.config import Settings
from gfms.database import make_engine, transaction
from gfms.extensions import register_extensions
from gfms.market import DemoProvider, FinnhubProvider, MarketData, MarketError, is_fresh
from gfms.market_status import MarketStatus
from gfms.models import (
    INITIAL_CASH,
    Account,
    Asset,
    CashEntry,
    LoginSession,
    Order,
    Trade,
    User,
    now,
)
from gfms.portfolio import portfolio
from gfms.quote_cache import RedisQuoteCache
from gfms.runtime import register_live, runtime_lifespan
from gfms.schemas import Credentials, OrderRequest
from gfms.security import digest, dummy_hash, hasher, verify_password
from gfms.trading import DomainError, cancel_order, execute_order, money, order_view
from gfms.workspaces import register_workspaces

bearer = HTTPBearer(auto_error=False)


def create_app(settings=None, engine=None, market=None):
    settings = settings or Settings()
    engine = engine or make_engine(settings.database_url)
    if market is None:
        provider = (
            DemoProvider()
            if settings.market_provider == "demo"
            else FinnhubProvider(settings.finnhub_api_key)
        )
        market = MarketData(
            provider,
            settings.quote_cache_seconds,
            RedisQuoteCache(settings.redis_url) if settings.redis_url else None,
        )
    app = FastAPI(
        lifespan=runtime_lifespan(engine, market, settings),
        title="GFMS Core Engine",
        version="0.1.0",
        description=(
            "Educational virtual stock trading. Demo mode uses synthetic prices. "
            "Register, log in, and paste the access_token into Authorize. "
            "All monetary responses are decimal strings in USD; timestamps are UTC Unix seconds."
        ),
    )
    app.state.engine = engine
    app.state.market = market
    frontend = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=frontend), name="static")

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})

    @app.exception_handler(DomainError)
    async def domain_error(_, error):
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return JSONResponse(
            status_code=error.status, content={"error": {"code": error.code}}, headers=headers
        )

    @app.exception_handler(MarketError)
    async def market_error(_, error):
        return JSONResponse(status_code=503, content={"error": {"code": error.code}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, error):
        # FastAPI's default includes submitted inputs; never echo passwords/tokens.
        errors = [{"location": list(e["loc"]), "message": e["msg"]} for e in error.errors()]
        return JSONResponse(
            status_code=422, content={"error": {"code": "VALIDATION_ERROR", "fields": errors}}
        )

    def current_user(
        authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ):
        if authorization is None or len(authorization.credentials) > 256:
            raise DomainError("AUTHENTICATION_REQUIRED", 401)
        with Session(engine) as db:
            session = db.get(LoginSession, digest(authorization.credentials))
            if not session or session.expires_at <= now():
                raise DomainError("INVALID_SESSION", 401)
            user = db.get(User, session.user_id)
            if not user or not user.is_active:
                raise DomainError("ACCOUNT_DISABLED", 403)
            return session.user_id

    user_dependency = Depends(current_user)

    @app.get("/api/health", tags=["System"])
    def health():
        with engine.connect() as connection:
            connection.execute(select(1))
        return {
            "status": "ok",
            "market_provider": settings.market_provider,
            "database": engine.dialect.name,
            "quote_max_age_seconds": settings.quote_max_age_seconds,
            "jobs": getattr(app.state, "jobs", {"enabled": False}),
            "quote_cache": market.shared_cache.status if market.shared_cache else "memory",
        }

    @app.post("/api/auth/register", status_code=201, tags=["Authentication"])
    def register(request: Credentials):
        password_hash = hasher.hash(request.password)
        try:
            with transaction(engine) as db:
                if db.scalar(select(User).where(User.email == request.email)):
                    raise DomainError("EMAIL_ALREADY_REGISTERED", 409)
                user = User(email=request.email, password_hash=password_hash)
                db.add(user)
                db.flush()
                account = Account(user_id=user.id)
                db.add(account)
                db.flush()
                db.add(
                    CashEntry(
                        account_id=account.id, entry_type="INITIAL_FUNDING", amount=INITIAL_CASH
                    )
                )
                result = {"id": user.id, "email": user.email, "cash_balance": money(account.cash)}
            return result
        except IntegrityError:
            # Only translate an actual duplicate; do not conceal other database faults.
            with Session(engine) as db:
                if db.scalar(select(User).where(User.email == request.email)):
                    raise DomainError("EMAIL_ALREADY_REGISTERED", 409) from None
            raise

    @app.post("/api/auth/login", tags=["Authentication"])
    def login(request: Credentials, response: Response):
        with Session(engine) as db:
            user = db.scalar(select(User).where(User.email == request.email))
            valid = verify_password(user.password_hash if user else dummy_hash, request.password)
            if not user or not valid or not user.is_active:
                raise DomainError("INVALID_CREDENTIALS", 401)
            user_id = user.id
        token = secrets.token_urlsafe(32)
        expires = now() + settings.session_hours * 3600
        with transaction(engine) as db:
            db.add(LoginSession(token_hash=digest(token), user_id=user_id, expires_at=expires))
        response.headers["Cache-Control"] = "no-store"
        return {"access_token": token, "token_type": "bearer", "expires_at": expires}

    @app.post("/api/auth/logout", status_code=204, tags=["Authentication"])
    def logout(
        authorization: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
        user_id: str = user_dependency,
    ):
        with transaction(engine) as db:
            session = db.get(LoginSession, digest(authorization.credentials))
            if session:
                db.delete(session)
        return Response(status_code=204)

    @app.get("/api/auth/me", tags=["Authentication"])
    def me(user_id: str = user_dependency):
        with Session(engine) as db:
            user = db.get(User, user_id)
            return {"id": user.id, "email": user.email, "is_admin": user.is_admin}

    @app.get("/api/assets", tags=["Market data"])
    def assets(user_id: str = user_dependency):
        with Session(engine) as db:
            return [
                {"symbol": a.symbol, "name": a.name, "currency": a.currency}
                for a in db.scalars(
                    select(Asset).where(Asset.enabled.is_(True)).order_by(Asset.symbol)
                )
            ]

    session_status = MarketStatus(settings)

    @app.get("/api/market-status", tags=["Market data"])
    def market_status(user_id: str = user_dependency):
        return session_status.get()

    @app.get("/api/quotes/{symbol}", tags=["Market data"])
    def quote(symbol: str, user_id: str = user_dependency):
        with Session(engine) as db:
            asset = db.get(Asset, symbol)
            if not asset or not asset.enabled:
                raise DomainError("ASSET_NOT_AVAILABLE", 404)
        price = market.quote(symbol)
        return {
            "symbol": symbol,
            "price": money(price.units),
            "currency": "USD",
            "provider": price.provider,
            "market_timestamp": price.market_timestamp,
            "fetched_at": price.fetched_at,
            "stale": not is_fresh(price, settings.quote_max_age_seconds),
        }

    @app.post("/api/orders", tags=["Trading"])
    def place_order(
        request: OrderRequest,
        idempotency_key: Annotated[
            str, Header(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$")
        ],
        user_id: str = user_dependency,
    ):
        return execute_order(engine, market, settings, user_id, idempotency_key, request)

    def own_account(db, user_id):
        return db.scalar(
            select(Account).where(Account.user_id == user_id, Account.scope == "personal")
        )

    @app.get("/api/orders", tags=["Trading"])
    def orders(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user_id: str = user_dependency,
    ):
        with Session(engine) as db:
            account = own_account(db, user_id)
            rows = db.scalars(
                select(Order)
                .where(Order.account_id == account.id)
                .order_by(Order.created_at.desc(), Order.id)
                .offset(offset)
                .limit(limit)
            )
            return {
                "items": [order_view(row, db) for row in rows],
                "limit": limit,
                "offset": offset,
            }

    @app.get("/api/orders/{order_id}", tags=["Trading"])
    def order(order_id: str, user_id: str = user_dependency):
        with Session(engine) as db:
            account = own_account(db, user_id)
            row = db.scalar(
                select(Order).where(Order.id == order_id, Order.account_id == account.id)
            )
            if not row:
                raise DomainError("ORDER_NOT_FOUND", 404)
            return order_view(row, db)

    @app.get("/api/trades", tags=["Trading"])
    def trades(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user_id: str = user_dependency,
    ):
        with Session(engine) as db:
            account = own_account(db, user_id)
            rows = db.execute(
                select(Trade, Order)
                .join(Order, Trade.order_id == Order.id)
                .where(Order.account_id == account.id)
                .order_by(Trade.executed_at.desc(), Trade.id)
                .offset(offset)
                .limit(limit)
            )
            return {
                "items": [
                    {
                        "id": t.id,
                        "order_id": o.id,
                        "symbol": o.symbol,
                        "side": o.side,
                        "quantity": t.quantity,
                        "price": money(t.price),
                        "realized_pnl": money(t.realized_pnl),
                        "executed_at": t.executed_at,
                    }
                    for t, o in rows
                ],
                "limit": limit,
                "offset": offset,
            }

    @app.get("/api/reports/trades.csv", tags=["Reports"])
    def export_trades(user_id: str = user_dependency):
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            [
                "trade_id",
                "order_id",
                "symbol",
                "side",
                "quantity",
                "price",
                "realized_pnl",
                "currency",
                "executed_at_utc",
            ]
        )
        with Session(engine) as db:
            account = own_account(db, user_id)
            rows = db.execute(
                select(Trade, Order)
                .join(Order, Trade.order_id == Order.id)
                .where(Order.account_id == account.id)
                .order_by(Trade.executed_at, Trade.id)
            )
            for trade, order in rows:
                # Prevent spreadsheet formulas in externally sourced symbol cells.
                symbol = order.symbol
                if symbol.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
                    symbol = "'" + symbol
                writer.writerow(
                    [
                        trade.id,
                        order.id,
                        symbol,
                        order.side,
                        trade.quantity,
                        money(trade.price),
                        money(trade.realized_pnl),
                        account.currency,
                        datetime.fromtimestamp(trade.executed_at, timezone.utc).isoformat(),
                    ]
                )
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="gfms-trades.csv"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/account/ledger", tags=["Portfolio"])
    def ledger(
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user_id: str = user_dependency,
    ):
        with Session(engine) as db:
            account = own_account(db, user_id)
            entries = db.scalars(
                select(CashEntry)
                .where(CashEntry.account_id == account.id)
                .order_by(CashEntry.created_at.desc(), CashEntry.id)
                .offset(offset)
                .limit(limit)
            )
            return {
                "items": [
                    {
                        "id": e.id,
                        "trade_id": e.trade_id,
                        "type": e.entry_type,
                        "amount": money(e.amount),
                        "created_at": e.created_at,
                    }
                    for e in entries
                ],
                "limit": limit,
                "offset": offset,
            }

    @app.get("/api/portfolio", tags=["Portfolio"])
    def get_portfolio(user_id: str = user_dependency):
        return portfolio(engine, market, settings, user_id)

    register_catalog(app, engine, settings, user_dependency)
    register_extensions(app, engine, market, settings, user_dependency)
    admin_dependency = register_administration(app, engine, user_dependency)
    register_workspaces(app, engine, market, settings, user_dependency, admin_dependency)
    register_live(app, engine, market, settings)

    @app.post("/api/orders/{order_id}/cancel", tags=["Trading"])
    def cancel(order_id: str, user_id: str = user_dependency):
        return cancel_order(engine, user_id, order_id)

    return app
