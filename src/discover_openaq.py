"""Step 1a - discover PM2.5 stations in Almaty and Astana through the OpenAQ v3 API.

Needs a free API key: register at https://explore.openaq.org and put the key in
the environment variable OPENAQ_API_KEY.

    export OPENAQ_API_KEY="..."          # Windows PowerShell: $env:OPENAQ_API_KEY="..."
    python -m src.discover_openaq

Outputs
-------
data/raw/openaq/locations_<City>.json   the untouched API response (raw data)
data/interim/stations.csv               one row per station, with a ``selected`` column

``selected`` is a *suggestion* (PM2.5 sensor, not mobile, long enough history).
Open stations.csv, look at it, and edit it by hand if you disagree - the next
steps only download stations with selected == True. You are responsible for the
choice, and you must be able to explain it in the defence.

If the API is unreachable from your network, you can write stations.csv by hand:
the required columns are city, location_id, name, provider, selected.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import pandas as pd

from .config import CITIES, get_paths
from .http_utils import make_session

API = "https://api.openaq.org/v3"
PM25_PARAMETER_ID = 2  # OpenAQ parameter id for PM2.5


def fetch_locations(session, api_key: str, bbox, limit: int = 1000) -> dict:
    params = {
        "bbox": ",".join(str(x) for x in bbox),
        "parameters_id": PM25_PARAMETER_ID,
        "limit": limit,
    }
    r = session.get(f"{API}/locations", params=params,
                    headers={"X-API-Key": api_key}, timeout=60)
    r.raise_for_status()
    return r.json()


def flatten(city: str, payload: dict) -> list[dict]:
    rows = []
    for loc in payload.get("results", []):
        sensors = loc.get("sensors") or []
        pm25 = [s for s in sensors if (s.get("parameter") or {}).get("name") == "pm25"]
        coords = loc.get("coordinates") or {}
        first = (loc.get("datetimeFirst") or {}).get("utc")
        last = (loc.get("datetimeLast") or {}).get("utc")
        licenses = "; ".join(
            str(l.get("name", "")) for l in (loc.get("licenses") or []) if isinstance(l, dict)
        )
        rows.append(dict(
            city=city,
            location_id=loc.get("id"),
            name=loc.get("name"),
            provider=(loc.get("provider") or {}).get("name"),
            owner=(loc.get("owner") or {}).get("name"),
            is_monitor=loc.get("isMonitor"),
            is_mobile=loc.get("isMobile"),
            lat=coords.get("latitude"),
            lon=coords.get("longitude"),
            first_utc=first,
            last_utc=last,
            has_pm25=bool(pm25),
            n_sensors=len(sensors),
            licenses=licenses,
        ))
    return rows


def suggest_selection(df: pd.DataFrame, first_before: str, last_after: str) -> pd.Series:
    first = pd.to_datetime(df["first_utc"], utc=True, errors="coerce")
    last = pd.to_datetime(df["last_utc"], utc=True, errors="coerce")
    ok = (
        df["has_pm25"].fillna(False).astype(bool)
        & ~df["is_mobile"].fillna(False).astype(bool)
        & (first <= pd.Timestamp(first_before, tz="UTC"))
        & (last >= pd.Timestamp(last_after, tz="UTC"))
    )
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--first-before", default="2024-01-01",
                    help="suggest only stations whose history starts before this date")
    ap.add_argument("--last-after", default="2026-06-01",
                    help="suggest only stations that reported after this date")
    args = ap.parse_args(argv)

    api_key = os.environ.get("OPENAQ_API_KEY")
    if not api_key:
        print("Set OPENAQ_API_KEY first (free key: https://explore.openaq.org).", file=sys.stderr)
        return 2

    paths = get_paths(args.data_dir)
    session = make_session()
    rows = []
    for city, meta in CITIES.items():
        payload = fetch_locations(session, api_key, meta["bbox"])
        (paths.raw_openaq / f"locations_{city}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        city_rows = flatten(city, payload)
        print(f"{city}: {len(city_rows)} locations with PM2.5 in bbox")
        rows += city_rows

    df = pd.DataFrame(rows)
    if df.empty:
        print("No stations found - check the bbox in src/config.py", file=sys.stderr)
        return 1
    df["selected"] = suggest_selection(df, args.first_before, args.last_after)
    df = df.sort_values(["city", "name"]).reset_index(drop=True)
    out = paths.interim / "stations.csv"
    df.to_csv(out, index=False)
    print(df.groupby("city")["selected"].agg(["size", "sum"]).rename(
        columns={"size": "found", "sum": "suggested"}))
    print(f"\nWrote {out}\nReview it, edit the 'selected' column if needed, then run:"
          "\n    python -m src.fetch_openaq")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
