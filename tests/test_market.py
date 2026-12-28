import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from gfms.market import FinnhubProvider, MarketData, MarketError, valid_price
from gfms.models import now


@pytest.mark.parametrize("value", [0, -1, "NaN", "Infinity", None, "bad", "0.0000001"])
def test_bad_prices_rejected(value):
    with pytest.raises(MarketError):
        valid_price(value)


def test_provider_parses_response_and_keeps_key_in_header(monkeypatch):
    timestamp = now()

    def fake_get(url, *, params, headers, timeout):
        assert params == {"symbol": "AAPL"}
        assert headers == {"X-Finnhub-Token": "test-key"}
        assert "test-key" not in url
        return httpx.Response(
            200, json={"c": 123.456789, "t": timestamp}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    price = FinnhubProvider("test-key").fetch("AAPL")
    assert price.units == 123456789
    assert price.market_timestamp == timestamp


@pytest.mark.parametrize(
    "payload", [{}, {"c": 0, "t": 1}, {"c": 100, "t": 0}, [], {"c": 100, "t": "invalid"}]
)
def test_provider_rejects_invalid_responses(monkeypatch, payload):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: httpx.Response(
            200, json=payload, request=httpx.Request("GET", "https://example.com")
        ),
    )
    with pytest.raises(MarketError):
        FinnhubProvider("test-key").fetch("AAPL")


def test_rate_limit_response_is_sanitized(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: httpx.Response(
            429,
            json={"error": "provider detail"},
            request=httpx.Request("GET", "https://example.com"),
        ),
    )
    with pytest.raises(MarketError, match="MARKET_DATA_UNAVAILABLE"):
        FinnhubProvider("test-key").fetch("AAPL")


def test_cache_avoids_repeated_provider_requests(system, monkeypatch):
    provider = system[2]
    calls = []
    original = provider.fetch

    def fetch(symbol):
        calls.append(symbol)
        return original(symbol)

    monkeypatch.setattr(provider, "fetch", fetch)
    market = MarketData(provider, 15)
    assert market.quote("AAPL") == market.quote("AAPL")
    assert calls == ["AAPL"]


def test_slow_symbol_does_not_block_other_quotes(system, monkeypatch):
    provider = system[2]
    started, release = threading.Event(), threading.Event()
    original = provider.fetch

    def fetch(symbol):
        if symbol == "AAPL":
            started.set()
            assert release.wait(5)
        return original(symbol)

    monkeypatch.setattr(provider, "fetch", fetch)
    market = MarketData(provider, 15)
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(market.quote, "AAPL")
        try:
            assert started.wait(2)
            assert pool.submit(market.quote, "MSFT").result(timeout=2).symbol == "MSFT"
        finally:
            release.set()
        assert slow.result().symbol == "AAPL"
