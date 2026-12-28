import time

from fastapi.testclient import TestClient
from redis import ConnectionError

from gfms.main import create_app
from gfms.market import DemoProvider, MarketData, Price
from gfms.models import now
from gfms.quote_cache import RedisQuoteCache


def test_background_jobs_capture_without_user_request(system, auth):
    client, engine, _, settings, market = system
    app = create_app(settings.model_copy(update={"background_jobs": True}), engine, market)
    with TestClient(app) as background:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            jobs = background.get("/api/health").json()["jobs"]
            if jobs["last_valuation_pass"]:
                break
            time.sleep(0.02)
        assert jobs["last_order_pass"] and jobs["last_valuation_pass"]
        assert jobs["last_error"] is None
        assert client.get("/api/analytics", headers=auth).json()["observations"] == 1


def test_redis_roundtrip_and_unavailable_fallback(monkeypatch):
    class Store:
        def __init__(self):
            self.data = {}

        def get(self, key):
            return self.data.get(key)

        def set(self, key, value, ex):
            assert ex == 15
            self.data[key] = value

    cache = RedisQuoteCache("redis://localhost:6379/0")
    cache.client = Store()
    price = Price("AAPL", 100000000, "demo", now(), now())
    cache.put(price, 15)
    assert cache.get("demo", "AAPL", 15) == price
    assert cache.get("finnhub", "AAPL", 15) is None
    cache.client.data["gfms:quote:v1:demo:AAPL"] = '{"units":"not a price"}'
    assert cache.get("demo", "AAPL", 15) is None

    def unavailable(*args):
        raise ConnectionError("fixture")

    monkeypatch.setattr(cache.client, "get", unavailable)
    gateway = MarketData(DemoProvider(), 15, cache)
    assert gateway.quote("AAPL").provider == "demo"
    assert cache.status == "unavailable_memory_fallback"
