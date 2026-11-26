#!/usr/bin/env python3
"""Create a device token for a node.

Prints the token (copy it into firmware/*/secrets.h as HS_DEVICE_TOKEN) and the
SQL that registers the device with only the token's SHA-256 hash. Run the SQL
in the Supabase SQL editor. The token is shown once and stored nowhere else.

    python tools/new_device_token.py hs-node-01 A01
"""

import hashlib
import re
import secrets
import sys


def main() -> int:
    if (
        len(sys.argv) != 3
        or not re.fullmatch(r"[a-z0-9-]{3,32}", sys.argv[1])
        or not re.fullmatch(r"[A-Z]{1,3}[0-9]{2}", sys.argv[2])
    ):
        print(__doc__)
        return 2
    device, athlete = sys.argv[1], sys.argv[2]
    token = secrets.token_hex(32)  # 256 bits
    digest = hashlib.sha256(token.encode()).hexdigest()
    print(f"Device token (secrets.h, HS_DEVICE_TOKEN):\n  {token}\n")
    print("SQL (Supabase SQL editor):")
    print(f"  insert into public.athletes (code) values ('{athlete}') on conflict (code) do nothing;")
    print(
        "  insert into public.devices (id, athlete_id, token_sha256)\n"
        f"  select '{device}', id, '{digest}' from public.athletes where code = '{athlete}'\n"
        "  on conflict (id) do update set token_sha256 = excluded.token_sha256, active = true;"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
