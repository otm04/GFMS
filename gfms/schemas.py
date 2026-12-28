from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.\-]{0,9}$")
    side: Literal["BUY", "SELL"]
    quantity: int = Field(strict=True, gt=0, le=1_000_000)

    type: Literal["MARKET", "LIMIT", "STOP"] = "MARKET"
    trigger_price: Decimal | None = Field(default=None, gt=0, le=10000000, decimal_places=6)

    @model_validator(mode="after")
    def validate_type(self):
        if (self.type == "MARKET") != (self.trigger_price is None):
            raise ValueError(
                "Market orders have no trigger; limit/stop orders require a trigger price."
            )
        if self.type == "STOP" and self.side != "SELL":
            raise ValueError("Stop-loss orders are sell orders for owned shares.")
        return self
