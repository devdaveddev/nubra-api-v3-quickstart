"""
Contract tests: does a payload match the real v3 option chain wire format (schema.py)?

- The real UAT capture (13:33 IST, 4 Dec 2026) must pass.
- The example JSON published on option-chain.html must fail on its put delta (ISS-4).
- A payload built from the Response Attributes table's field names must fail on key names (ISS-1).

Run: pytest -v
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schema import OptionChainResponse

FIXTURES = Path(__file__).parent / "fixtures"
REAL_SNAPSHOT = FIXTURES / "nifty_20261204_1333_20261208.json"
DOCS_EXAMPLE = FIXTURES / "docs_example_option_chain.json"
DOCS_TABLE_PAYLOAD = FIXTURES / "docs_attributes_table_payload.json"


def load(path: Path) -> dict:
    data = json.loads(path.read_text())
    data.pop("_comment", None)  # fixture annotation, not part of the payload
    return data


def errors_for(path: Path) -> list[dict]:
    with pytest.raises(ValidationError) as exc:
        OptionChainResponse.model_validate(load(path))
    return exc.value.errors()


def locs(errors: list[dict]) -> set[str]:
    return {".".join(str(p) for p in e["loc"]) for e in errors}


# ---- Real wire response passes ---------------------------------------------

def test_real_snapshot_validates():
    resp = OptionChainResponse.model_validate(load(REAL_SNAPSHOT))
    chain = resp.chain
    assert chain.asset == "NIFTY"
    assert chain.expiry == "20261208"
    assert len(chain.ce) == len(chain.pe) == 104


def test_real_snapshot_atm_straddle_in_inr():
    chain = OptionChainResponse.model_validate(load(REAL_SNAPSHOT)).chain
    call, put = chain.at_strike(chain.atm)
    assert chain.atm_inr == 25700.00
    assert chain.spot_inr == 25691.50
    assert round(call.ltp_inr + put.ltp_inr, 2) == 291.45
    assert round((call.ltp_inr + put.ltp_inr) * call.ls, 2) == 18944.25


def test_real_snapshot_has_nulls_the_schema_must_allow():
    chain = OptionChainResponse.model_validate(load(REAL_SNAPSHOT)).chain
    rows = chain.ce + chain.pe
    assert any(r.iv is None for r in rows)
    assert any(r.volume is None for r in rows)
    assert all(r.prev_oi is None for r in rows)


# ---- ISS-4: published example has a positive put delta ----------------------

def test_docs_example_fails_as_published():
    errors = errors_for(DOCS_EXAMPLE)
    # The published example also omits wire fields the real response always has.
    assert {"exchange", "chain.underlying_instrument",
            "chain.ce.0.symbol", "chain.pe.0.prev_oi"} <= locs(errors)


def docs_example_with_omitted_fields_filled() -> dict:
    """The published example, plus the wire fields it leaves out (copied from the real
    snapshot), so the only thing left to judge is the data the example actually shows."""
    data = load(DOCS_EXAMPLE)
    real = load(REAL_SNAPSHOT)
    data["exchange"] = real["exchange"]
    data["chain"]["underlying_instrument"] = real["chain"]["underlying_instrument"]
    for side, suffix in (("ce", "CE"), ("pe", "PE")):
        for row in data["chain"][side]:
            row.setdefault("symbol", f"NIFTY{row['sp'] // 100}{suffix}")
            row.setdefault("prev_oi", None)
    return data


def test_docs_example_fails_only_on_positive_put_delta():
    with pytest.raises(ValidationError) as exc:
        OptionChainResponse.model_validate(docs_example_with_omitted_fields_filled())
    errors = exc.value.errors()
    assert len(errors) == 1, f"expected only the put delta error, got: {locs(errors)}"
    assert errors[0]["loc"] == ("chain", "pe")
    assert "put delta must be <= 0" in errors[0]["msg"]
    assert "0.9808698" in errors[0]["msg"]


# ---- ISS-1: field names from the Response Attributes table are not the wire keys

TABLE_NAME_TO_WIRE_KEY = {
    "chain.at_the_money_strike": "chain.atm",
    "chain.current_price": "chain.cp",
    "chain.ce.0.timestamp": "chain.ce.0.ts",
    "chain.ce.0.strike_price": "chain.ce.0.sp",
    "chain.ce.0.lot_size": "chain.ce.0.ls",
    "chain.ce.0.last_traded_price": "chain.ce.0.ltp",
    "chain.ce.0.last_traded_price_change": "chain.ce.0.ltpchg",
    "chain.ce.0.open_interest": "chain.ce.0.oi",
}


def test_docs_table_names_fail_validation():
    errors = errors_for(DOCS_TABLE_PAYLOAD)
    extra = {".".join(map(str, e["loc"])) for e in errors if e["type"] == "extra_forbidden"}
    missing = {".".join(map(str, e["loc"])) for e in errors if e["type"] == "missing"}

    # Every documented name is rejected as unknown ...
    assert set(TABLE_NAME_TO_WIRE_KEY) <= extra
    # ... and the real wire key it should have been is reported missing.
    assert set(TABLE_NAME_TO_WIRE_KEY.values()) <= missing


def test_docs_table_omits_wire_fields():
    missing = {".".join(map(str, e["loc"])) for e in errors_for(DOCS_TABLE_PAYLOAD) if e["type"] == "missing"}
    for key in ("chain.ce.0.symbol", "chain.ce.0.inst_id", "chain.ce.0.prev_oi",
                "chain.underlying_instrument", "chain.exchange"):
        assert key in missing
