"""Step 1c - download hourly ERA5 reanalysis weather from Open-Meteo.

Open-Meteo's historical API needs no key for non-commercial use (fair use:
< 10 000 calls/day) and its data is licensed CC BY 4.0, so it must be credited
("Weather data by Open-Meteo.com", https://open-meteo.com/).

    python -m src.fetch_weather

One JSON file per city and year is saved untouched in data/raw/weather/.
Times are requested in GMT (the API default) so that everything can be joined
in UTC and converted to local time only for daily aggregation.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from .config import CITIES, END_DATE, START_DATE, get_paths
from .http_utils import make_session

URL = "https://archive-api.open-meteo.com/v1/archive"

BASE_VARS = [
    "temperature_2m", "relative_humidity_2m", "dew_point_2m", "precipitation",
    "snowfall", "surface_pressure", "cloud_cover", "wind_speed_10m",
    "wind_direction_10m", "wind_gusts_10m", "shortwave_radiation",
]
# Useful for temperature-inversion proxies, but not every reanalysis exposes
# them. We probe each one with a tiny request and keep only what works.
OPTIONAL_VARS = ["boundary_layer_height", "temperature_850hPa", "temperature_925hPa"]


def _request(session, lat, lon, start, end, variables):
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start, "end_date": end,
        "hourly": ",".join(variables),
        "wind_speed_unit": "ms",
    }
    return session.get(URL, params=params, timeout=120)


def probe_optional(session, lat, lon) -> list[str]:
    ok = []
    for var in OPTIONAL_VARS:
        try:
            r = _request(session, lat, lon, "2023-01-10", "2023-01-12", [var])
            if r.status_code == 200:
                vals = (r.json().get("hourly") or {}).get(var) or []
                if any(v is not None for v in vals):
                    ok.append(var)
        except Exception:
            pass
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--start", default=START_DATE)
    ap.add_argument("--end", default=END_DATE)
    args = ap.parse_args(argv)

    paths = get_paths(args.data_dir)
    start = dt.date.fromisoformat(args.start)
    # ERA5 is published with ~5 days delay
    end = min(dt.date.fromisoformat(args.end), dt.date.today() - dt.timedelta(days=7))
    session = make_session()

    first_city = next(iter(CITIES.values()))
    extra = probe_optional(session, first_city["lat"], first_city["lon"])
    variables = BASE_VARS + extra
    print("Variables:", ", ".join(variables))
    (paths.raw_weather / "_variables_used.json").write_text(
        json.dumps({"variables": variables, "optional_available": extra}, indent=1))

    for city, meta in CITIES.items():
        for year in range(start.year, end.year + 1):
            s = max(start, dt.date(year, 1, 1))
            e = min(end, dt.date(year, 12, 31))
            dest = paths.raw_weather / f"weather_{city}_{year}.json"
            if dest.exists():
                print(f"{city} {year}: exists, skipped")
                continue
            r = _request(session, meta["lat"], meta["lon"], s.isoformat(), e.isoformat(), variables)
            if r.status_code != 200:
                print(f"{city} {year}: HTTP {r.status_code} {r.text[:200]}", file=sys.stderr)
                return 1
            dest.write_text(r.text, encoding="utf-8")
            print(f"{city} {year}: saved {dest.name} ({len(r.content) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
