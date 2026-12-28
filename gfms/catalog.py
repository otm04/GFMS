"""Provider-validated USD stock/ETF discovery; no arbitrary symbols accepted."""

import re
import threading
import time
from urllib.parse import urlparse

import httpx
from fastapi import Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gfms.database import transaction
from gfms.market import MarketError
from gfms.models import Asset
from gfms.trading import DomainError


class Catalog:
    def __init__(self, settings):
        self.settings = settings
        self.rows = None
        self.expires = 0
        self.lock = threading.Lock()

    def all(self):
        if self.settings.market_provider == "demo":
            return []
        with self.lock:
            if self.rows is not None and time.monotonic() < self.expires:
                return self.rows
            try:
                response = httpx.get(
                    "https://finnhub.io/api/v1/stock/symbol",
                    params={"exchange": "US"},
                    headers={"X-Finnhub-Token": self.settings.finnhub_api_key},
                    timeout=15,
                )
                if response.status_code in (301, 302, 307, 308):
                    target = response.headers.get("location", "")
                    parsed = urlparse(target)
                    if parsed.scheme != "https" or parsed.hostname != "static2.finnhub.io":
                        raise ValueError
                    # Do not forward the API key to the catalog download host.
                    response = httpx.get(target, timeout=15)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, list):
                    raise ValueError
                rows = {}
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    symbol = item.get("symbol", "")
                    if (
                        not isinstance(symbol, str)
                        or not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", symbol)
                        or item.get("currency") != "USD"
                        or item.get("type") not in ("Common Stock", "ETP", "ADR")
                        or item.get("mic") not in ("XNAS", "XNYS", "ARCX", "XASE", "BATS")
                    ):
                        continue
                    rows[symbol] = {
                        "symbol": symbol,
                        "name": str(item.get("description") or symbol)[:100],
                        "currency": "USD",
                        "type": item["type"],
                    }
                self.rows = list(rows.values())
                self.expires = time.monotonic() + 86400
                return self.rows
            except (httpx.HTTPError, ValueError, KeyError):
                raise MarketError("CATALOG_UNAVAILABLE") from None


def register_catalog(app, engine, settings, user_dependency):
    catalog = Catalog(settings)
    app.state.catalog = catalog

    @app.get("/api/markets/search", tags=["Market data"])
    def search(q: str = Query(min_length=1, max_length=80), user_id: str = user_dependency):
        query = q.strip().upper()
        matches = [
            r for r in catalog.all() if query and query in r["symbol"] + " " + r["name"].upper()
        ]
        matches.sort(
            key=lambda r: (r["symbol"] != query, not r["symbol"].startswith(query), r["symbol"])
        )
        return {
            "items": matches[:30],
            "total": len(matches),
            "scope": "US-listed USD stocks and ETFs",
        }

    @app.post("/api/markets/assets/{symbol}", tags=["Market data"])
    def add_asset(symbol: str, user_id: str = user_dependency):
        symbol = symbol.upper()
        row = next((r for r in catalog.all() if r["symbol"] == symbol), None)
        if row is None:
            raise DomainError("ASSET_NOT_AVAILABLE", 404)
        try:
            with transaction(engine) as db:
                asset = db.get(Asset, symbol)
                if asset is not None and not asset.enabled:
                    raise DomainError("ASSET_NOT_AVAILABLE", 404)
                if asset is None:
                    db.add(Asset(symbol=symbol, name=row["name"], currency="USD"))
        except IntegrityError:
            with Session(engine) as db:
                asset = db.get(Asset, symbol)
                if asset is None or not asset.enabled:
                    raise
        return row
