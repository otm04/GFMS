"""Provider-reported US exchange session; never infer opening from quote freshness."""

import threading
import time

import httpx


class MarketStatus:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.cached = None
        self.expires = 0

    def get(self):
        with self.lock:
            if self.cached and time.monotonic() < self.expires:
                return self.cached
            result = {
                "state": "unknown",
                "exchange": "US",
                "checked_at": int(time.time()),
                "detail": "Session status unavailable. Quote freshness still controls execution.",
            }
            if self.settings.market_provider == "demo":
                result.update(
                    state="simulation",
                    detail="Synthetic demo prices; no exchange session restriction.",
                )
            else:
                try:
                    response = httpx.get(
                        "https://finnhub.io/api/v1/stock/market-status",
                        params={"exchange": "US"},
                        headers={"X-Finnhub-Token": self.settings.finnhub_api_key},
                        timeout=4,
                    )
                    response.raise_for_status()
                    data = response.json()
                    if type(data.get("isOpen")) is bool:
                        result.update(
                            state="open" if data["isOpen"] else "closed",
                            detail=(
                                "US session reported by Finnhub. Halts and delays "
                                "may differ."
                            ),
                        )
                except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                    pass
            self.cached, self.expires = result, time.monotonic() + 60
            return result
