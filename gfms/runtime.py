"""Polling-based paper execution, valuation scheduling and authenticated push delivery."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from gfms.analytics import analytics, capture
from gfms.competition_results import finalize_due
from gfms.gamification import leaderboard
from gfms.market import MarketError, is_fresh
from gfms.models import Account, Asset, LoginSession, Order, User, now
from gfms.portfolio import portfolio
from gfms.security import digest
from gfms.trading import DomainError, money, order_view, process_open_orders

logger = logging.getLogger(__name__)


def runtime_lifespan(engine, market, settings):
    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        app.state.jobs = {
            "enabled": settings.background_jobs,
            "last_order_pass": None,
            "last_valuation_pass": None,
            "last_error": None,
        }

        def tick(valuation_due):
            process_open_orders(engine, market, settings)
            finalize_due(engine, settings)
            app.state.jobs["last_order_pass"] = now()
            if valuation_due:
                with Session(engine) as db:
                    accounts = list(
                        db.execute(
                            select(Account.id, Account.user_id)
                            .join(User, User.id == Account.user_id)
                            .where(User.is_active.is_(True), ~Account.scope.like("replay:%"))
                        )
                    )
                for account_id, user_id in accounts:
                    try:
                        capture(engine, market, settings, user_id, account_id)
                    except (DomainError, MarketError):
                        # Incomplete/stale valuations must never become performance history.
                        continue
                app.state.jobs["last_valuation_pass"] = now()
            app.state.jobs["last_error"] = None

        async def worker():
            next_valuation = 0
            while not stop.is_set():
                due = time.monotonic() >= next_valuation
                try:
                    await asyncio.to_thread(tick, due)
                    if due:
                        next_valuation = time.monotonic() + settings.valuation_interval_seconds
                except Exception:
                    # Database URLs and provider responses must not enter logs.
                    app.state.jobs["last_error"] = "BACKGROUND_PASS_FAILED"
                    logger.error(
                        "GFMS background pass failed; inspect database and provider health."
                    )
                try:
                    await asyncio.wait_for(stop.wait(), settings.order_poll_seconds)
                except TimeoutError:
                    pass

        task = asyncio.create_task(worker()) if settings.background_jobs else None
        yield
        stop.set()
        if task:
            await task

    return lifespan


def register_live(app, engine, market, settings):
    def authenticated(token):
        if not isinstance(token, str) or len(token) > 256:
            return None
        with Session(engine) as db:
            session = db.get(LoginSession, digest(token))
            user = db.get(User, session.user_id) if session and session.expires_at > now() else None
            return user.id if user and user.is_active else None

    def symbols_from(message):
        values = message.get("symbols", []) if isinstance(message, dict) else []
        if not isinstance(values, list):
            return []
        return list(dict.fromkeys(v for v in values[:8] if isinstance(v, str) and len(v) <= 10))

    def payload(user_id, requested_symbols):
        holdings = portfolio(engine, market, settings, user_id)
        with Session(engine) as db:
            account = db.scalar(
                select(Account).where(Account.user_id == user_id, Account.scope == "personal")
            )
            orders = [
                order_view(o, db)
                for o in db.scalars(
                    select(Order)
                    .where(Order.account_id == account.id)
                    .order_by(Order.created_at.desc(), Order.id)
                    .limit(20)
                )
            ]
            symbols = list(
                db.scalars(
                    select(Asset.symbol).where(
                        Asset.enabled.is_(True), Asset.symbol.in_(requested_symbols)
                    )
                )
            )
        quotes = []
        for symbol in symbols:
            try:
                p = market.quote(symbol)
                quotes.append(
                    {
                        "symbol": p.symbol,
                        "price": money(p.units),
                        "provider": p.provider,
                        "market_timestamp": p.market_timestamp,
                        "fetched_at": p.fetched_at,
                        "stale": not is_fresh(p, settings.quote_max_age_seconds),
                    }
                )
            except MarketError:
                continue
        return {
            "type": "update",
            "timestamp": now(),
            "portfolio": holdings,
            "analytics": analytics(engine, settings, user_id),
            "orders": orders,
            "quotes": quotes,
            "leaderboard": leaderboard(engine, settings, user_id),
        }

    @app.websocket("/api/live")
    async def live(socket: WebSocket):
        origin = socket.headers.get("origin")
        if origin and urlsplit(origin).netloc != socket.headers.get("host"):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            message = await asyncio.wait_for(socket.receive_json(), timeout=10)
            token = message.get("token") if isinstance(message, dict) else None
            symbols = symbols_from(message)
            while True:
                user_id = await asyncio.to_thread(authenticated, token)
                if not user_id:
                    await socket.close(code=1008)
                    return
                update = await asyncio.to_thread(payload, user_id, symbols)
                # Re-check after slow provider calls, including logout/disable during fetch.
                if not await asyncio.to_thread(authenticated, token):
                    await socket.close(code=1008)
                    return
                await socket.send_json(update)
                try:
                    message = await asyncio.wait_for(
                        socket.receive_json(), settings.websocket_interval_seconds
                    )
                    symbols = symbols_from(message)
                    # Clients cannot force faster refresh by sending arbitrary messages.
                    await asyncio.sleep(settings.websocket_interval_seconds)
                except TimeoutError:
                    pass
        except (WebSocketDisconnect, TimeoutError, ValueError, RuntimeError):
            return
