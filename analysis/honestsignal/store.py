"""Thin client for the Supabase REST API (PostgREST), plus a local demo store.

Server-side code (dashboard backend, scheduled job) uses the service-role key
from an environment variable or Streamlit secrets; it is never sent to a
browser. Without credentials the dashboard runs on synthetic demo data.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd
import requests


@dataclass
class SupabaseRest:
    url: str
    key: str
    timeout: float = 20.0

    @classmethod
    def from_env(cls) -> SupabaseRest | None:
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        return cls(url.rstrip("/"), key) if url and key else None

    def _headers(self, extra: dict | None = None) -> dict:
        h = {"apikey": self.key, "Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if extra:
            h.update(extra)
        return h

    def select(self, table: str, params: dict | None = None) -> pd.DataFrame:
        r = requests.get(
            f"{self.url}/rest/v1/{table}",
            headers=self._headers(),
            params=params or {"select": "*"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return pd.DataFrame(r.json())

    def insert(self, table: str, rows: list[dict] | dict, upsert_on: str | None = None) -> list[dict]:
        prefer = "return=representation"
        params = {}
        if upsert_on:
            prefer += ",resolution=merge-duplicates"
            params["on_conflict"] = upsert_on
        r = requests.post(
            f"{self.url}/rest/v1/{table}",
            headers=self._headers({"Prefer": prefer}),
            params=params,
            json=rows,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def rpc(self, fn: str, args: dict) -> object:
        r = requests.post(
            f"{self.url}/rest/v1/rpc/{fn}", headers=self._headers(), json=args, timeout=self.timeout
        )
        r.raise_for_status()
        return r.json() if r.content else None
