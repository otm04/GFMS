"""European options, constant volatility/rates, continuous dividend yield.

Reference: MIT 15.401 Lecture 6 (Black-Scholes); faculty validation still required.
https://web.mit.edu/astomper/www/univie/pof/Chapter%206.pdf
"""

import math

from pydantic import BaseModel, ConfigDict, Field


class OptionInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    spot: float = Field(ge=0.000001, le=1e7)
    strike: float = Field(ge=0.000001, le=1e7)
    days: float = Field(ge=0.01, le=3650)
    volatility_pct: float = Field(ge=0.01, le=500)
    rate_pct: float = Field(ge=-20, le=100)
    dividend_pct: float = Field(default=0, ge=0, le=100)


def price_options(inputs):
    s, k, t = inputs.spot, inputs.strike, inputs.days / 365
    sigma, r, q = inputs.volatility_pct / 100, inputs.rate_pct / 100, inputs.dividend_pct / 100

    def cdf(x):
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))

    d1 = (math.log(s / k) + (r - q + sigma**2 / 2) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    discount, carry = math.exp(-r * t), math.exp(-q * t)
    gamma = carry * math.exp(-d1 * d1 / 2) / (math.sqrt(2 * math.pi) * s * sigma * math.sqrt(t))
    return {
        "call": {
            "price": max(0, s * carry * cdf(d1) - k * discount * cdf(d2)),
            "delta": carry * cdf(d1),
            "gamma": gamma,
        },
        "put": {
            "price": max(0, k * discount * cdf(-d2) - s * carry * cdf(-d1)),
            "delta": carry * (cdf(d1) - 1),
            "gamma": gamma,
        },
        "assumptions": "European exercise; constant volatility/rates; continuous dividend yield; "
        "ACT/365. Per-share theoretical values, not executable quotes. Faculty review pending.",
    }
