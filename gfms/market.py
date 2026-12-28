import threading
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

from gfms.models import SCALE, now


class MarketError(Exception):
    def __init__(self, code="MARKET_DATA_UNAVAILABLE"):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Price:
    symbol: str
    units: int
    provider: str
    market_timestamp: int
    fetched_at: int


def valid_price(value) -> int:
    try:
        price = Decimal(str(value))
        if not price.is_finite() or not 0 < price <= Decimal("10000000"):
            raise ValueError
        units = int((price * SCALE).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if units <= 0:
            raise ValueError
        return units
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        raise MarketError() from None


def is_fresh(price: Price, max_age: int, at=None) -> bool:
    age = (now() if at is None else at) - price.market_timestamp
    return 0 <= age <= max_age


class DemoProvider:
    """Explicitly synthetic, fixed prices; no network access or real market claims."""

    name = "demo"
    prices = {"AAPL": "100", "MSFT": "200", "GOOGL": "150"}

    def fetch(self, symbol):
        if symbol not in self.prices:
            raise MarketError()
        timestamp = now()
        return Price(symbol, valid_price(self.prices[symbol]), self.name, timestamp, timestamp)


class FinnhubProvider:
    name = "finnhub"

    def __init__(self, api_key):
        if not api_key:
            raise ValueError("FINNHUB_API_KEY is required for MARKET_PROVIDER=finnhub")
        self.api_key = api_key

    def fetch(self, symbol):
        try:
            response = httpx.get(
                "https://finnhub.io/api/v1/quote",
                params={"symbol": symbol},
                headers={"X-Finnhub-Token": self.api_key},
                timeout=8,
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            price = valid_price(data["c"])
            timestamp = data["t"]
            if type(timestamp) is not int or not 0 < timestamp <= now():
                raise ValueError
            return Price(symbol, price, self.name, timestamp, now())
        except (httpx.HTTPError, KeyError, ValueError, TypeError, OverflowError):
            # Do not expose provider responses or credentials in errors.
            raise MarketError() from None


class MarketData:
    def __init__(self, provider, cache_seconds, shared_cache=None):
        self.provider = provider
        self.cache_seconds = cache_seconds
        self.cache = {}
        self.lock = threading.Lock()
        self.symbol_locks = {}
        self.provider_slots = threading.BoundedSemaphore(4)
        self.shared_cache = shared_cache

    def quote(self, symbol):
        # Collapse same-symbol requests without blocking unrelated instruments.
        with self.lock:
            symbol_lock = self.symbol_locks.setdefault(symbol, threading.Lock())
        with symbol_lock:
            cached = self.cache.get(symbol)
            if cached and now() - cached.fetched_at < self.cache_seconds:
                return cached
            if self.shared_cache:
                shared = self.shared_cache.get(self.provider.name, symbol, self.cache_seconds)
                if shared:
                    self.cache[symbol] = shared
                    return shared
            with self.provider_slots:
                price = self.provider.fetch(symbol)
            self.cache[symbol] = price
            if self.shared_cache:
                self.shared_cache.put(price, self.cache_seconds)
            return price
