from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./gfms.db"
    market_provider: Literal["demo", "finnhub"] = "demo"
    finnhub_api_key: str = ""
    quote_max_age_seconds: int = Field(default=120, ge=1, le=3600)
    quote_cache_seconds: int = Field(default=15, ge=0, le=300)
    session_hours: int = Field(default=12, ge=1, le=168)

    redis_url: str = ""
    background_jobs: bool = True
    order_poll_seconds: int = Field(default=30, ge=5, le=300)
    valuation_interval_seconds: int = Field(default=3600, ge=60, le=86400)
    websocket_interval_seconds: int = Field(default=30, ge=5, le=300)
