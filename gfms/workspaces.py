"""Competition and replay balances are isolated from personal trading accounts."""

from decimal import Decimal
from typing import Annotated

from fastapi import Header
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gfms.competition_results import competition_results
from gfms.database import transaction
from gfms.market import MarketError, Price, is_fresh
from gfms.models import (
    INITIAL_CASH,
    SCALE,
    Account,
    AdminAudit,
    Asset,
    CashEntry,
    Competition,
    Order,
    ReplayDataset,
    ReplayPoint,
    ReplayRun,
    User,
    now,
    uid,
)
from gfms.portfolio import portfolio
from gfms.schemas import OrderRequest
from gfms.trading import (
    DomainError,
    check_rules,
    execute_order,
    fill_order,
    money,
    order_view,
    triggered,
)

Symbol = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9.-]{0,9}$")]
Money = Annotated[Decimal, Field(gt=0, le=10000000, decimal_places=6)]


class CompetitionInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    initial_cash: Money
    allowed_symbols: list[Symbol] = Field(default_factory=list, max_length=100)
    starts_at: int = Field(gt=0)
    ends_at: int = Field(gt=0)

    @model_validator(mode="after")
    def dates(self):
        if self.ends_at <= max(self.starts_at, now()):
            raise ValueError("End must be after start and in the future.")
        return self


class PointInput(BaseModel):
    symbol: Symbol
    timestamp: int = Field(gt=0)
    price: Money


class DatasetInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=300)
    points: list[PointInput] = Field(min_length=2, max_length=10000)

    @model_validator(mode="after")
    def valid_history(self):
        keys = {(p.symbol, p.timestamp) for p in self.points}
        if len(keys) != len(self.points) or any(p.timestamp > now() for p in self.points):
            raise ValueError("Historical points must be unique and must not be in the future.")
        return self


class ReplayMarket:
    name = "replay"

    def __init__(self, engine, run_id):
        self.engine, self.run_id, self.provider = engine, run_id, self

    def clock(self):
        with Session(self.engine) as db:
            return db.get(ReplayRun, self.run_id).clock

    def quote(self, symbol):
        with Session(self.engine) as db:
            run = db.get(ReplayRun, self.run_id)
            point = db.scalar(
                select(ReplayPoint)
                .where(
                    ReplayPoint.dataset_id == run.dataset_id,
                    ReplayPoint.symbol == symbol,
                    ReplayPoint.timestamp <= run.clock,
                )
                .order_by(ReplayPoint.timestamp.desc())
                .limit(1)
            )
            if not point:
                raise MarketError("REPLAY_QUOTE_UNAVAILABLE")
            return Price(symbol, point.price, self.name, point.timestamp, run.clock)

    def validate_clock(self, db, account, price):
        run = db.scalar(select(ReplayRun).where(ReplayRun.account_id == account.id))
        if not run or run.clock != price.fetched_at:
            raise DomainError("REPLAY_CLOCK_CHANGED", 409)


def fund(db, user_id, scope, cash):
    account = Account(user_id=user_id, scope=scope, cash=cash)
    db.add(account)
    db.flush()
    db.add(CashEntry(account_id=account.id, entry_type="INITIAL_FUNDING", amount=cash))
    return account


def register_workspaces(app, engine, market, settings, user_dependency, admin_dependency):
    @app.post("/api/admin/competitions", tags=["Administration"])
    def create_competition(body: CompetitionInput, actor: str = admin_dependency):
        with transaction(engine) as db:
            for symbol in body.allowed_symbols:
                asset = db.get(Asset, symbol)
                if not asset or not asset.enabled:
                    raise DomainError("ASSET_NOT_AVAILABLE", 404)
            row = Competition(
                name=body.name,
                initial_cash=int(body.initial_cash * SCALE),
                allowed_symbols=",".join(sorted(set(body.allowed_symbols))),
                starts_at=body.starts_at,
                ends_at=body.ends_at,
                created_by=actor,
            )
            db.add(row)
            db.flush()
            db.add(AdminAudit(actor_id=actor, action="competition.create", target=row.id))
            return {"id": row.id}

    @app.get("/api/competitions", tags=["Competitions"])
    def competitions(user_id: str = user_dependency):
        with Session(engine) as db:
            scopes = {
                a.scope: a.id for a in db.scalars(select(Account).where(Account.user_id == user_id))
            }
            return [
                {
                    "id": c.id,
                    "name": c.name,
                    "initial_cash": money(c.initial_cash),
                    "allowed_symbols": c.allowed_symbols.split(",") if c.allowed_symbols else [],
                    "starts_at": c.starts_at,
                    "ends_at": c.ends_at,
                    "account_id": scopes.get("competition:" + c.id),
                }
                for c in db.scalars(
                    select(Competition).order_by(Competition.starts_at.desc()).limit(100)
                )
            ]

    @app.post("/api/competitions/{competition_id}/join", tags=["Competitions"])
    def join(competition_id: str, user_id: str = user_dependency):
        with transaction(engine) as db:
            db.scalar(select(User).where(User.id == user_id).with_for_update())
            c = db.scalar(
                select(Competition).where(Competition.id == competition_id).with_for_update()
            )
            if not c or now() >= c.ends_at:
                raise DomainError("COMPETITION_CLOSED", 409)
            scope = "competition:" + c.id
            account = db.scalar(
                select(Account).where(Account.user_id == user_id, Account.scope == scope)
            )
            account = account or fund(db, user_id, scope, c.initial_cash)
            return {"account_id": account.id}

    @app.get("/api/competitions/{competition_id}/leaderboard", tags=["Competitions"])
    def leaderboard(competition_id: str, user_id: str = user_dependency):
        return competition_results(engine, settings, competition_id, user_id)

    @app.post("/api/admin/replay/datasets", tags=["Administration"])
    def import_history(body: DatasetInput, actor: str = admin_dependency):
        with transaction(engine) as db:
            # Catalog registration is separate, so an import cannot silently enable an asset.
            for symbol in {p.symbol for p in body.points}:
                if not db.get(Asset, symbol):
                    raise DomainError("REGISTER_DATASET_ASSETS_FIRST", 409)
            dataset = ReplayDataset(name=body.name, source=body.source, created_by=actor)
            db.add(dataset)
            db.flush()
            db.add_all(
                [
                    ReplayPoint(
                        dataset_id=dataset.id,
                        symbol=p.symbol,
                        timestamp=p.timestamp,
                        price=int(p.price * SCALE),
                    )
                    for p in body.points
                ]
            )
            db.add(AdminAudit(actor_id=actor, action="replay.import", target=dataset.id))
            return {"id": dataset.id, "points": len(body.points)}

    @app.get("/api/replay/datasets", tags=["Historical replay"])
    def datasets(user_id: str = user_dependency):
        with Session(engine) as db:
            return [
                {"id": d.id, "name": d.name, "source": d.source}
                for d in db.scalars(select(ReplayDataset).order_by(ReplayDataset.name).limit(100))
            ]

    @app.post("/api/replay/datasets/{dataset_id}/runs", tags=["Historical replay"])
    def start_replay(dataset_id: str, user_id: str = user_dependency):
        with transaction(engine) as db:
            db.scalar(select(User).where(User.id == user_id).with_for_update())
            timestamp = db.scalar(
                select(func.min(ReplayPoint.timestamp)).where(ReplayPoint.dataset_id == dataset_id)
            )
            if timestamp is None:
                raise DomainError("DATASET_NOT_FOUND", 404)
            run_id = uid()
            account = fund(db, user_id, "replay:" + run_id, INITIAL_CASH)
            db.add(
                ReplayRun(id=run_id, account_id=account.id, dataset_id=dataset_id, clock=timestamp)
            )
            return {"id": run_id, "account_id": account.id, "clock": timestamp}

    @app.get("/api/workspaces", tags=["Workspaces"])
    def workspaces(user_id: str = user_dependency):
        with Session(engine) as db:
            return [
                {"id": a.id, "scope": a.scope}
                for a in db.scalars(
                    select(Account).where(Account.user_id == user_id).order_by(Account.scope)
                )
            ]

    def context(account_id, user_id):
        with Session(engine) as db:
            account = db.get(Account, account_id)
            if not account or account.user_id != user_id:
                raise DomainError("ACCOUNT_NOT_FOUND", 404)
            if account.scope.startswith("replay:"):
                return ReplayMarket(engine, account.scope.split(":", 1)[1])
        return market

    @app.get("/api/workspaces/{account_id}", tags=["Workspaces"])
    def workspace(account_id: str, user_id: str = user_dependency):
        gateway = context(account_id, user_id)
        result = portfolio(engine, gateway, settings, user_id, account_id)
        with Session(engine) as db:
            result["orders"] = [
                order_view(o, db)
                for o in db.scalars(
                    select(Order)
                    .where(Order.account_id == account_id)
                    .order_by(Order.created_at.desc(), Order.id)
                    .limit(50)
                )
            ]
            run = db.scalar(select(ReplayRun).where(ReplayRun.account_id == account_id))
            if run:
                result["clock"] = run.clock
                result["symbols"] = list(
                    db.scalars(
                        select(ReplayPoint.symbol)
                        .where(ReplayPoint.dataset_id == run.dataset_id)
                        .distinct()
                        .order_by(ReplayPoint.symbol)
                    )
                )
        return result

    @app.post("/api/workspaces/{account_id}/orders", tags=["Workspaces"])
    def place(
        account_id: str,
        body: OrderRequest,
        idempotency_key: Annotated[
            str, Header(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$")
        ],
        user_id: str = user_dependency,
    ):
        return execute_order(
            engine,
            context(account_id, user_id),
            settings,
            user_id,
            idempotency_key,
            body,
            account_id,
        )

    @app.post("/api/workspaces/{account_id}/advance", tags=["Historical replay"])
    def advance(account_id: str, user_id: str = user_dependency):
        gateway = context(account_id, user_id)
        if not isinstance(gateway, ReplayMarket):
            raise DomainError("NOT_REPLAY_ACCOUNT", 409)
        with transaction(engine) as db:
            account = db.scalar(select(Account).where(Account.id == account_id).with_for_update())
            run = db.get(ReplayRun, gateway.run_id)
            timestamp = db.scalar(
                select(func.min(ReplayPoint.timestamp)).where(
                    ReplayPoint.dataset_id == run.dataset_id, ReplayPoint.timestamp > run.clock
                )
            )
            if timestamp is None:
                raise DomainError("REPLAY_COMPLETE", 409)
            run.clock = timestamp
            # Advance and evaluate the recorded tick in one account-locked transaction.
            # Concurrent advances cannot skip a trigger or consume a future quote.
            for order in db.scalars(
                select(Order)
                .where(Order.account_id == account_id, Order.status == "OPEN")
                .order_by(Order.created_at, Order.id)
            ):
                point = db.scalar(
                    select(ReplayPoint)
                    .where(
                        ReplayPoint.dataset_id == run.dataset_id,
                        ReplayPoint.symbol == order.symbol,
                        ReplayPoint.timestamp <= timestamp,
                    )
                    .order_by(ReplayPoint.timestamp.desc())
                    .limit(1)
                )
                if not point:
                    continue
                price = Price(point.symbol, point.price, "replay", point.timestamp, timestamp)
                if not is_fresh(price, settings.quote_max_age_seconds, at=timestamp):
                    continue
                try:
                    check_rules(db, account, order.symbol)
                except DomainError as error:
                    order.status, order.rejection_code = "REJECTED", error.code
                    continue
                if triggered(order, price):
                    fill_order(db, account, order, price)
        return {"clock": timestamp}
