"""Project configuration: paths, cities and analysis constants.

Everything that a teammate might want to change lives here, so that the rest of
the code has no magic numbers.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# --- study area -------------------------------------------------------------
# bbox = (min_lon, min_lat, max_lon, max_lat); used to discover OpenAQ stations.
# lat/lon = point used for the Open-Meteo reanalysis grid cell.
CITIES = {
    "Almaty": dict(lat=43.24, lon=76.92, bbox=(76.75, 43.10, 77.15, 43.45)),
    "Astana": dict(lat=51.17, lon=71.43, bbox=(71.20, 50.95, 71.75, 51.35)),
}

# Kazakhstan moved Almaty and Astana from UTC+6 to UTC+5 on 2024-03-01.
# Using the IANA zone (not a fixed offset) handles that correctly.
LOCAL_TZ = "Asia/Almaty"

START_DATE = "2021-01-01"
END_DATE = "2026-11-30"  # capped at run time to "today - 7 days" (data publication lag)

# --- analysis constants -----------------------------------------------------
HEATING_MONTHS = (10, 11, 12, 1, 2, 3, 4)  # Oct-Apr, "heating season"
WHO_24H = 15.0  # WHO 2021 air quality guideline, 24-h mean PM2.5, ug/m3
USG_THRESHOLD = 35.5  # US EPA "unhealthy for sensitive groups" lower bound, ug/m3

# --- cleaning thresholds (documented in reports/cleaning_log.md) -------------
PM25_MAX_PLAUSIBLE = 1000.0  # ug/m3; above this we treat the reading as sensor saturation
STUCK_HOURS = 8  # identical value for >= this many consecutive hours -> stuck sensor
SPIKE_MIN_VALUE = 150.0  # isolated spike must exceed this ...
SPIKE_RATIO = 4.0  # ... and be this many times larger than both neighbours
MIN_HOURS_PER_DAY = 18  # a station-day / city-day needs this many valid hours
MIN_VALID_DAYS_PER_STATION = 180  # stations with fewer valid days are dropped

RANDOM_SEED = 42

# City colours: categorical slots 1 and 2 of the validated reference palette
# (blue, orange), assigned in fixed order. Color follows the entity: Almaty is
# always blue and Astana always orange, in every chart. Do not cycle or reassign.
CITY_COLORS = {"Almaty": "#257de0", "Astana": "#f47230"}


@dataclass(frozen=True)
class Paths:
    data: Path
    raw_openaq: Path
    raw_weather: Path
    interim: Path
    processed: Path
    reports: Path
    figures: Path
    tables: Path

    def make(self) -> "Paths":
        for p in (self.raw_openaq, self.raw_weather, self.interim, self.processed,
                  self.figures, self.tables):
            p.mkdir(parents=True, exist_ok=True)
        return self


def get_paths(data_dir: str | os.PathLike | None = None) -> Paths:
    """Resolve project paths.

    ``data_dir`` (or env ``PROJECT_DATA_DIR``) lets you point the whole pipeline
    at another folder, e.g. ``data/synthetic`` for a dry run. Reports of a
    non-default data dir go *inside* it so that dry-run output never mixes with
    real results.
    """
    chosen = data_dir or os.environ.get("PROJECT_DATA_DIR")
    default = ROOT / "data"
    data = Path(chosen).resolve() if chosen else default
    reports = ROOT / "reports" if data == default.resolve() else data / "reports"
    return Paths(
        data=data,
        raw_openaq=data / "raw" / "openaq",
        raw_weather=data / "raw" / "weather",
        interim=data / "interim",
        processed=data / "processed",
        reports=reports,
        figures=reports / "figures",
        tables=reports / "tables",
    ).make()
