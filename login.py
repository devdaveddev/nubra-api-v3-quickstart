"""
Log in to the Nubra REST API v3 and save the session token for quickstart.py.

Runs the four documented login calls (rest-api-v3/authentication.html):
  1. POST /sendphoneotp     {phone, skip_totp}  -> temp_token
  2. POST /sendphoneotp     {phone} + x-temp-token -> new temp_token, OTP sent
  3. POST /verifyphoneotp   {phone, otp} + x-temp-token + x-device-id -> auth_token
  4. POST /verifypin        {pin} + Bearer auth_token + x-device-id -> session_token

The PIN is typed hidden, and no token is ever printed. The session is saved to
~/.nubra_session.json (permissions 600), outside the repository.

Usage:
  python login.py                 # UAT, prompts for phone, OTP and PIN
  python login.py --env prod      # PROD
  python login.py --device-id demo1

Requires: pip install requests
"""

import argparse
import getpass
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests

BASE_URLS = {"uat": "https://uatapi.nubra.io", "prod": "https://api.nubra.io"}
SESSION_FILE = Path(os.environ.get("NUBRA_SESSION_FILE", Path.home() / ".nubra_session.json"))
SECRET_KEYS = {"temp_token", "auth_token", "session_token"}


def redact(body):
    """Hide token values before anything is printed."""
    if isinstance(body, dict):
        return {k: ("<hidden>" if k in SECRET_KEYS else redact(v)) for k, v in body.items()}
    return body


def post(base, path, payload, headers, step):
    try:
        resp = requests.post(f"{base}{path}", json=payload,
                             headers={"Content-Type": "application/json", **headers}, timeout=15)
    except requests.RequestException as e:
        sys.exit(f"Step {step} ({path}): could not reach the API: {e}")
    try:
        body = resp.json()
    except ValueError:
        body = {"raw": resp.text[:300]}
    if not resp.ok:
        sys.exit(f"Step {step} ({path}) failed with HTTP {resp.status_code}: {json.dumps(redact(body))}")
    return body


def need(body, key, step, path):
    """Return body[key], or stop with the API's own message if it isn't there."""
    if key not in body:
        sys.exit(f"Step {step} ({path}): expected '{key}' in the response but got: "
                 f"{json.dumps(redact(body))}\n(next={body.get('next')!r}: the account may use a different login flow, e.g. TOTP.)")
    return body[key]


def main():
    ap = argparse.ArgumentParser(description="Log in to Nubra and save the session token.")
    ap.add_argument("--env", choices=BASE_URLS, default="uat")
    ap.add_argument("--device-id", default=None, help="any string you choose, reused on every call (default: demo1)")
    args = ap.parse_args()

    base = os.environ.get("NUBRA_BASE_URL", BASE_URLS[args.env])
    device_id = args.device_id or input("Device id [demo1]: ").strip() or "demo1"
    phone = input("Phone number: ").strip()

    # 1. Start login
    body = post(base, "/sendphoneotp", {"phone": phone, "skip_totp": False}, {}, 1)
    temp = need(body, "temp_token", 1, "/sendphoneotp")
    print("1/4 Login started.")

    # 2. Send the OTP (the docs' example for this step has a trailing comma; this payload is valid JSON)
    body = post(base, "/sendphoneotp", {"phone": phone}, {"x-temp-token": temp}, 2)
    temp = need(body, "temp_token", 2, "/sendphoneotp")
    print(f"2/4 {body.get('message', 'OTP sent')}.")

    # 3. Verify the OTP
    otp = input("OTP: ").strip()
    body = post(base, "/verifyphoneotp", {"phone": phone, "otp": otp},
                {"x-temp-token": temp, "x-device-id": device_id}, 3)
    auth = need(body, "auth_token", 3, "/verifyphoneotp")
    print("3/4 OTP verified.")

    # 4. Verify the PIN (no x-temp-token on this call)
    pin = getpass.getpass("PIN (hidden): ")
    body = post(base, "/verifypin", {"pin": pin},
                {"Authorization": f"Bearer {auth}", "x-device-id": device_id}, 4)
    session = need(body, "session_token", 4, "/verifypin")

    SESSION_FILE.write_text(json.dumps({
        "session_token": session,
        "device_id": device_id,
        "base_url": base,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }))
    SESSION_FILE.chmod(0o600)
    print(f"4/4 {body.get('message', 'Logged in')}. Session saved to {SESSION_FILE} (token not shown).")
    print("Now run: python quickstart.py")


if __name__ == "__main__":
    main()
