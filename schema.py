"""
Pydantic v2 model of the REST API v3 option chain response, as it arrives on the wire.

GET /optionchains/{instrument}?exchange=NSE&expiry=YYYYMMDD

Conventions encoded here:
  - Paise:   integer prices in paise (1 INR = 100 paise). Use .inr() helpers to convert.
  - EpochNs: integer Unix timestamps in nanoseconds.
  - Nullable on the wire: iv, volume, prev_oi (and ltpchg in the published example).
  - Delta signs: calls (ce) have delta >= 0, puts (pe) have delta <= 0.

Usage:
  python schema.py fixtures/nifty_20261204_1333_20261208.json
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

IST = timezone(timedelta(hours=5, minutes=30))

# ---- Unit types ------------------------------------------------------------

Paise = Annotated[int, Field(ge=0, description="Price in integer paise; divide by 100 for INR")]
EpochNs = Annotated[int, Field(gt=0, description="Unix epoch timestamp in nanoseconds")]
YYYYMMDD = Annotated[str, Field(pattern=r"^\d{8}$", description="Date as YYYYMMDD")]


def to_inr(paise: int) -> float:
    return paise / 100


def to_datetime(ns: int) -> datetime:
    return datetime.fromtimestamp(ns / 1e9, IST)


# ---- Models ----------------------------------------------------------------

class WireModel(BaseModel):
    # strict: no silent coercion (e.g. "2570000" or 25700.0 will not pass as Paise)
    # forbid: any key not modelled here is an error, so the schema stays in sync with the wire
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Option(WireModel):
    ref_id: int = Field(description="Instrument reference id")
    symbol: str = Field(description="Trading symbol, e.g. NIFTY26D0825700CE")
    inst_id: int
    ts: EpochNs = Field(description="Last update time")
    sp: Paise = Field(description="Strike price")
    ls: int = Field(gt=0, description="Lot size (units per lot)")
    ltp: Paise = Field(description="Last traded price")
    ltpchg: float | None = Field(description="Change in last traded price, percent")
    iv: float | None = Field(description="Implied volatility as a decimal (0.1333 = 13.33%)")
    delta: float
    gamma: float
    theta: float
    vega: float
    oi: int = Field(ge=0, description="Open interest")
    volume: int | None = Field(ge=0, description="Traded volume")
    prev_oi: int | None = Field(ge=0, description="Previous open interest")

    @property
    def strike_inr(self) -> float:
        return to_inr(self.sp)

    @property
    def ltp_inr(self) -> float:
        return to_inr(self.ltp)

    @property
    def updated_at(self) -> datetime:
        return to_datetime(self.ts)


class UnderlyingInstrument(WireModel):
    ref_id: int
    zanskar_id: int
    asset: str
    stock_name: str
    series: str
    expiry: int
    exchange: str
    option_type: str
    derivative_type: str
    strike_price: int
    asset_type: str
    zanskar_name: str
    display_name: str
    derivative_types: list[str]
    tick_size: int
    freeze_qty_limit: int
    company_name: str | None
    unique_id: str
    lot_size: int
    is_etf: bool
    ltp: int
    prev_close: int
    change: int


class OptionChain(WireModel):
    asset: str
    exchange: Literal["NSE", "BSE", "MCX"]
    expiry: YYYYMMDD
    ce: list[Option] = Field(description="Calls, one per strike")
    pe: list[Option] = Field(description="Puts, one per strike")
    atm: Paise = Field(description="At-the-money strike chosen by the API")
    cp: Paise = Field(description="Current price of the underlying")
    all_expiries: list[YYYYMMDD]
    underlying_instrument: UnderlyingInstrument

    @field_validator("ce")
    @classmethod
    def call_deltas_non_negative(cls, rows: list[Option]) -> list[Option]:
        bad = [f"{r.symbol} (sp={r.sp}, delta={r.delta})" for r in rows if r.delta < 0]
        if bad:
            raise ValueError(f"call delta must be >= 0; got negative for: {', '.join(bad)}")
        return rows

    @field_validator("pe")
    @classmethod
    def put_deltas_non_positive(cls, rows: list[Option]) -> list[Option]:
        bad = [f"{r.symbol} (sp={r.sp}, delta={r.delta})" for r in rows if r.delta > 0]
        if bad:
            raise ValueError(f"put delta must be <= 0; got positive for: {', '.join(bad)}")
        return rows

    @model_validator(mode="after")
    def atm_is_a_listed_strike(self) -> OptionChain:
        strikes = {r.sp for r in self.ce} & {r.sp for r in self.pe}
        if strikes and self.atm not in strikes:
            raise ValueError(f"atm {self.atm} is not a strike present in both ce and pe")
        return self

    @property
    def spot_inr(self) -> float:
        return to_inr(self.cp)

    @property
    def atm_inr(self) -> float:
        return to_inr(self.atm)

    def at_strike(self, sp: int) -> tuple[Option, Option]:
        """(call, put) at strike `sp` (paise)."""
        call = next(r for r in self.ce if r.sp == sp)
        put = next(r for r in self.pe if r.sp == sp)
        return call, put


class OptionChainResponse(WireModel):
    chain: OptionChain
    exchange: str
    message: str


# ---- CLI -------------------------------------------------------------------

def main(paths: list[str]) -> int:
    failed = 0
    for path in paths:
        with open(path) as f:
            raw = json.load(f)
        try:
            resp = OptionChainResponse.model_validate(raw)
        except ValidationError as e:
            failed += 1
            print(f"FAIL {path}: {e.error_count()} error(s)")
            for err in e.errors():
                loc = ".".join(str(p) for p in err["loc"])
                print(f"  - {loc}: {err['msg']}")
            continue
        c = resp.chain
        call, put = c.at_strike(c.atm)
        print(f"OK   {path}: {c.asset} {c.expiry}, {len(c.ce)} strikes, "
              f"spot {c.spot_inr:,.2f}, ATM {c.atm_inr:,.2f}, "
              f"straddle {call.ltp_inr + put.ltp_inr:,.2f} INR/unit")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
