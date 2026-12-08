# Nubra option chain: quick-start and docs contract tests

Python 3.10+.

```bash
pip install requests "pydantic>=2" pytest
```

## Files

| File | What it is |
|---|---|
| `login.py` | Runs the four-step login and saves the session privately for `quickstart.py`. |
| `quickstart.py` | Fetches the NIFTY option chain for the nearest expiry, finds the ATM strike and prints the straddle price per unit and per lot. |
| `schema.py` | Pydantic v2 model of the real v3 option chain response (wire keys, paise, epoch nanoseconds, nullable fields, delta-sign rules). |
| `test_docs_contract.py` | pytest checks of payloads against `schema.py`. |
| `openapi_option_chain.yaml` | OpenAPI 3.1 description of the endpoint using the real wire keys, with `x-unit` metadata. |
| `fixtures/` | Test payloads (see below). |

## Run the quick-start

Against the API. `login.py` runs the four login calls (`/sendphoneotp` twice, `/verifyphoneotp`, `/verifypin`), asks for the OTP and a hidden PIN, and saves the session to `~/.nubra_session.json` (outside the repo, permissions 600). No token is printed.

```bash
python login.py          # add --env prod for PROD
python quickstart.py
```

Or set the session yourself:

```bash
export NUBRA_SESSION_TOKEN="<session_token from /verifypin>"
export NUBRA_DEVICE_ID="<the x-device-id you logged in with>"
python quickstart.py
```

`quickstart.py` uses the environment you logged in to (UAT by default, `https://uatapi.nubra.io`). `NUBRA_BASE_URL` overrides it.

Offline, against the saved snapshot:

```bash
python quickstart.py --file fixtures/nifty_20261204_1333_20261208.json
```

```
NIFTY option chain, expiry 20261208 (as of 2026-12-04 13:33:02 IST)
Spot (cp):         25,691.50
ATM strike:        25,700.00
CE NIFTY26D0825700CE:   168.30  IV 13.33%
PE NIFTY26D0825700PE:   123.15  IV 13.35%
Straddle / unit:      291.45 INR
Straddle / lot:    18,944.25 INR  (lot size 65)
```

## Run the contract tests

```bash
pytest -v
```

| Fixture | Source | Expected |
|---|---|---|
| `nifty_20261204_1333_20261208.json` | Real UAT response, NIFTY, 4 Dec 2026 13:33 IST, expiry 2026-12-08 | passes |
| `docs_example_option_chain.json` | Example JSON published on `rest-api-v3/market-data/option-chain.html` | fails: positive put delta, plus omitted wire fields |
| `docs_attributes_table_payload.json` | Payload using the field names in that page's Response Attributes table | fails: names are not the wire keys |

To validate any saved response by hand:

```bash
python schema.py path/to/response.json
```

## Units

- `sp`, `ltp`, `atm`, `cp`: integer paise. Divide by 100 for INR.
- `ts`: Unix epoch nanoseconds.
- `iv`, `volume`, `prev_oi`, `ltpchg`: may be `null`.
