"""Redis holds disposable quotes only. Ledger and authentication remain in PostgreSQL."""

import json
import time
from dataclasses import asdict

from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from gfms.market import Price
from gfms.models import SCALE, now


class RedisQuoteCache:
    def __init__(self, url):
        self.client = Redis.from_url(
            url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
            retry=Retry(NoBackoff(), 0),
            decode_responses=True,
        )
        self.status = "not_checked"
        self.retry_after = 0

    def get(self, provider, symbol, ttl):
        if time.monotonic() < self.retry_after:
            return None
        try:
            raw = self.client.get(f"gfms:quote:v1:{provider}:{symbol}")
            self.status = "connected"
            if not raw:
                return None
            price = Price(**json.loads(raw))
            if (
                price.symbol == symbol
                and price.provider == provider
                and type(price.units) is int
                and 0 < price.units <= 10000000 * SCALE
                and type(price.fetched_at) is int
                and 0 <= now() - price.fetched_at < ttl
                and type(price.market_timestamp) is int
                and 0 < price.market_timestamp <= now()
            ):
                return price
        except RedisError:
            self.status, self.retry_after = "unavailable_memory_fallback", time.monotonic() + 30
        except (ValueError, TypeError):
            self.status = "invalid_entry_ignored"
        return None

    def put(self, price, ttl):
        if ttl <= 0 or time.monotonic() < self.retry_after:
            return
        try:
            self.client.set(
                f"gfms:quote:v1:{price.provider}:{price.symbol}",
                json.dumps(asdict(price)),
                ex=max(1, ttl),
            )
            self.status = "connected"
        except RedisError:
            self.status, self.retry_after = "unavailable_memory_fallback", time.monotonic() + 30
