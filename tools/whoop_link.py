#!/usr/bin/env python3
"""Print a one-time WHOOP authorisation link for an athlete.

The link sends the athlete to WHOOP's consent page; WHOOP then redirects to
the whoop-oauth Edge Function, which checks the signed state and stores the
tokens server-side. The state expires after 30 minutes.

Environment: WHOOP_CLIENT_ID, WHOOP_STATE_SECRET, SUPABASE_URL
    python tools/whoop_link.py A01
"""

import base64
import hashlib
import hmac
import os
import sys
import time
from urllib.parse import urlencode

SCOPES = "offline read:recovery read:sleep read:cycles read:workout read:profile"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    athlete = sys.argv[1]
    client_id = os.environ["WHOOP_CLIENT_ID"]
    secret = os.environ["WHOOP_STATE_SECRET"]
    redirect = os.environ["SUPABASE_URL"].rstrip("/") + "/functions/v1/whoop-oauth"
    expiry = int(time.time()) + 30 * 60
    mac = hmac.new(secret.encode(), f"{athlete}.{expiry}".encode(), hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(mac).decode().rstrip("=")
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": SCOPES,
            "state": f"{athlete}.{expiry}.{sig}",
        }
    )
    print(f"https://api.prod.whoop.com/oauth/oauth2/auth?{query}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
