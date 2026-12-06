"""
Nubra quick-start: NIFTY ATM straddle from the option chain (REST API v3).

What it does
  1. Fetches the NIFTY option chain for the nearest expiry.
  2. Reads the ATM strike from the `atm` field and checks it against `cp`.
  3. Prints the ATM straddle price (CE ltp + PE ltp) per unit and per lot.

Units (as observed in live UAT responses)
  - sp, ltp, atm, cp are integers in paise   -> divide by 100 for INR
  - ts is epoch nanoseconds
  - iv, volume, prev_oi can be null

Run against the API (needs a session token from the login flow,
see rest-api-v3/authentication.html):
  export NUBRA_SESSION_TOKEN="eyJh..."
  export NUBRA_DEVICE_ID="TS123"     # the same device id you logged in with
  python quickstart.py

Run offline against a saved response body:
  python quickstart.py --file option_chain.json

Requires: pip install requests
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

BASE_URL = "https://uatapi.nubra.io"  # PROD: https://api.nubra.io
SYMBOL = "NIFTY"
EXCHANGE = "NSE"
IST = timezone(timedelta(hours=5, minutes=30))


def inr(paise):
    """Convert integer paise to rupees."""
    return paise / 100


def fetch_chain(expiry=None):
    """GET /optionchains/{symbol}. `expiry` is YYYYMMDD; omit it to let the API choose."""
    token = os.environ.get("NUBRA_SESSION_TOKEN")
    device_id = os.environ.get("NUBRA_DEVICE_ID")
    if not token or not device_id:
        sys.exit("Set NUBRA_SESSION_TOKEN and NUBRA_DEVICE_ID first.")

    params = {"exchange": EXCHANGE}  # always pass exchange explicitly
    if expiry:
        params["expiry"] = expiry

    resp = requests.get(
        f"{BASE_URL}/optionchains/{SYMBOL}",
        params=params,
        headers={
            "Authorization": f"Bearer {token}",
            "x-device-id": device_id,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


def fetch_nearest_expiry_chain():
    """Fetch once to learn the expiries, then make sure we hold the nearest one."""
    data = fetch_chain()
    nearest = min(data["chain"]["all_expiries"])  # YYYYMMDD strings sort correctly
    if data["chain"]["expiry"] != nearest:
        data = fetch_chain(expiry=nearest)
    return data


def atm_straddle(data):
    chain = data["chain"]

    # Index both sides by strike (sp, in paise).
    calls = {row["sp"]: row for row in chain["ce"]}
    puts = {row["sp"]: row for row in chain["pe"]}

    atm = chain["atm"]  # ATM strike chosen by the API, in paise
    spot = chain["cp"]  # current price of the underlying, in paise

    # Check: the listed strike nearest to spot should equal the API's atm.
    strikes = sorted(set(calls) & set(puts))
    nearest = min(strikes, key=lambda s: abs(s - spot))
    if nearest != atm:
        print(f"Note: API atm {inr(atm):.2f} differs from nearest strike "
              f"to spot {inr(nearest):.2f}; using API atm.")

    ce, pe = calls[atm], puts[atm]
    lot_size = ce["ls"]

    straddle = inr(ce["ltp"]) + inr(pe["ltp"])
    return {
        "expiry": chain["expiry"],
        "spot": inr(spot),
        "atm": inr(atm),
        "ce_symbol": ce.get("symbol"),
        "pe_symbol": pe.get("symbol"),
        "ce_ltp": inr(ce["ltp"]),
        "pe_ltp": inr(pe["ltp"]),
        "ce_iv": ce.get("iv"),  # may be null
        "pe_iv": pe.get("iv"),
        "lot_size": lot_size,
        "straddle_unit": straddle,
        "straddle_lot": straddle * lot_size,
        "as_of": datetime.fromtimestamp(max(ce["ts"], pe["ts"]) / 1e9, IST),
    }


def fmt_iv(iv):
    return "n/a" if iv is None else f"{iv * 100:.2f}%"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--file", help="parse a saved option chain JSON instead of calling the API")
    args = parser.parse_args()

    if args.file:
        with open(args.file) as f:
            data = json.load(f)
    else:
        data = fetch_nearest_expiry_chain()

    r = atm_straddle(data)
    print(f"{SYMBOL} option chain, expiry {r['expiry']} (as of {r['as_of']:%Y-%m-%d %H:%M:%S} IST)")
    print(f"Spot (cp):        {r['spot']:>10,.2f}")
    print(f"ATM strike:       {r['atm']:>10,.2f}")
    print(f"CE {r['ce_symbol']}: {r['ce_ltp']:>8,.2f}  IV {fmt_iv(r['ce_iv'])}")
    print(f"PE {r['pe_symbol']}: {r['pe_ltp']:>8,.2f}  IV {fmt_iv(r['pe_iv'])}")
    print(f"Straddle / unit:  {r['straddle_unit']:>10,.2f} INR")
    print(f"Straddle / lot:   {r['straddle_lot']:>10,.2f} INR  (lot size {r['lot_size']})")


if __name__ == "__main__":
    main()
