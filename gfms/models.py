"""Money is stored as integer millionths of a dollar, including on SQLite.

This avoids SQLite's floating-point NUMERIC affinity and permits exact ledger checks.
API prices are rounded to six decimal places with ROUND_HALF_UP.
"""

import time
import uuid

from sqlalchemy import JSON, BigInteger, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCALE = 1_000_000
INITIAL_CASH = 100_000 * SCALE


def uid() -> str:
    return str(uuid.uuid4())


def now() -> int:
    return int(time.time())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
    is_admin: Mapped[bool] = mapped_column(default=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(default=True, server_default="1")


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[int] = mapped_column(BigInteger)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("cash >= 0", name="cash_nonnegative"),
        UniqueConstraint("user_id", "scope", name="account_user_scope_unique"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    scope: Mapped[str] = mapped_column(String(80), default="personal", server_default="personal")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    cash: Mapped[int] = mapped_column(BigInteger, default=INITIAL_CASH)


class Asset(Base):
    __tablename__ = "assets"
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    enabled: Mapped[bool] = mapped_column(default=True)


class Quote(Base):
    __tablename__ = "quotes"
    __table_args__ = (CheckConstraint("price > 0", name="quote_price_positive"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    symbol: Mapped[str] = mapped_column(ForeignKey("assets.symbol"), index=True)
    price: Mapped[int] = mapped_column(BigInteger)
    provider: Mapped[str] = mapped_column(String(20))
    market_timestamp: Mapped[int] = mapped_column(BigInteger)
    fetched_at: Mapped[int] = mapped_column(BigInteger, default=now)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("account_id", "idempotency_key", name="order_request_unique"),
        CheckConstraint("quantity > 0", name="order_quantity_positive"),
        CheckConstraint("side IN ('BUY', 'SELL')", name="order_side_valid"),
        CheckConstraint(
            "status IN ('OPEN', 'FILLED', 'REJECTED', 'CANCELLED')", name="order_status_valid"
        ),
        CheckConstraint(
            "(order_type = 'MARKET' AND trigger_price IS NULL) OR "
            "(order_type = 'LIMIT' AND trigger_price IS NOT NULL AND trigger_price > 0) OR "
            "(order_type = 'STOP' AND side = 'SELL' "
            "AND trigger_price IS NOT NULL AND trigger_price > 0)",
            name="order_trigger_valid",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    symbol: Mapped[str] = mapped_column(ForeignKey("assets.symbol"))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int]
    status: Mapped[str] = mapped_column(String(10))
    order_type: Mapped[str] = mapped_column(String(10), default="MARKET", server_default="MARKET")
    trigger_price: Mapped[int | None] = mapped_column(BigInteger)
    provider: Mapped[str] = mapped_column(String(20), default="demo", server_default="demo")
    rejection_code: Mapped[str | None] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="position_quantity_nonnegative"),
        CheckConstraint("cost_basis >= 0", name="position_cost_nonnegative"),
    )
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    symbol: Mapped[str] = mapped_column(ForeignKey("assets.symbol"), primary_key=True)
    quantity: Mapped[int] = mapped_column(default=0)
    cost_basis: Mapped[int] = mapped_column(BigInteger, default=0)


class Trade(Base):
    __tablename__ = "trades"
    __table_args__ = (CheckConstraint("quantity > 0 AND price > 0", name="trade_positive"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"))
    quantity: Mapped[int]
    price: Mapped[int] = mapped_column(BigInteger)
    realized_pnl: Mapped[int] = mapped_column(BigInteger, default=0)
    executed_at: Mapped[int] = mapped_column(BigInteger, default=now)


class CashEntry(Base):
    __tablename__ = "cash_ledger"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    trade_id: Mapped[str | None] = mapped_column(ForeignKey("trades.id"), unique=True)
    entry_type: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)


class ValuationSnapshot(Base):
    __tablename__ = "valuation_snapshots"
    __table_args__ = (CheckConstraint("total_value > 0", name="snapshot_positive"),)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), primary_key=True)
    total_value: Mapped[int] = mapped_column(BigInteger)
    cash: Mapped[int] = mapped_column(BigInteger)
    captured_at: Mapped[int] = mapped_column(BigInteger, default=now)


class BadgeAward(Base):
    __tablename__ = "badge_awards"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    awarded_at: Mapped[int] = mapped_column(BigInteger, default=now)


class LeagueEntry(Base):
    __tablename__ = "league_entries"
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    alias: Mapped[str] = mapped_column(String(40), unique=True)
    joined_at: Mapped[int] = mapped_column(BigInteger, default=now)


class Competition(Base):
    __tablename__ = "competitions"
    __table_args__ = (
        CheckConstraint("initial_cash > 0 AND ends_at > starts_at", name="competition_rules_valid"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100))
    initial_cash: Mapped[int] = mapped_column(BigInteger)
    allowed_symbols: Mapped[str] = mapped_column(String(2000), default="")
    starts_at: Mapped[int] = mapped_column(BigInteger)
    ends_at: Mapped[int] = mapped_column(BigInteger)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class CompetitionFinal(Base):
    __tablename__ = "competition_finals"
    competition_id: Mapped[str] = mapped_column(ForeignKey("competitions.id"), primary_key=True)
    finalized_at: Mapped[int] = mapped_column(BigInteger)
    cutoff: Mapped[int] = mapped_column(BigInteger)
    provider: Mapped[str] = mapped_column(String(40))
    results: Mapped[list] = mapped_column(JSON)


class ReplayDataset(Base):
    __tablename__ = "replay_datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(300))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class ReplayPoint(Base):
    __tablename__ = "replay_points"
    __table_args__ = (CheckConstraint("price > 0 AND timestamp > 0", name="replay_point_valid"),)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("replay_datasets.id"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    timestamp: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    price: Mapped[int] = mapped_column(BigInteger)


class ReplayRun(Base):
    __tablename__ = "replay_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), unique=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("replay_datasets.id"))
    clock: Mapped[int] = mapped_column(BigInteger)


class AdminAudit(Base):
    __tablename__ = "admin_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(50))
    target: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[int] = mapped_column(BigInteger, default=now)
