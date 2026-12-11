"""Helpers so that the notebooks stay short and always run from the project root."""
from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path

import pandas as pd

from . import config as C
from . import features as F


def setup(data_dir: str | None = None):
    """chdir to the project root, silence noisy warnings, return Paths.

    ``data_dir`` defaults to env PROJECT_DATA_DIR, then to ./data (the real data).
    Set PROJECT_DATA_DIR=data/synthetic to try the notebooks offline with fake data.
    """
    root = Path.cwd().resolve()
    if root.name == "notebooks":
        root = root.parent
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    warnings.filterwarnings("ignore")
    paths = C.get_paths(data_dir or os.environ.get("PROJECT_DATA_DIR"))
    from . import plots as P
    P.WATERMARK = ("SYNTHETIC DATA - dry run, not real"
                   if (paths.data / "SYNTHETIC_DATA_README.txt").exists() else None)
    if P.WATERMARK:
        print("WARNING: using SYNTHETIC data - nothing here is a real result.")
    return paths


def load_clean(paths):
    f_h, f_w = paths.interim / "openaq_hourly_clean.csv.gz", paths.interim / "weather_hourly_clean.csv.gz"
    if not (f_h.exists() and f_w.exists()):
        raise FileNotFoundError("Cleaned files not found. Run notebook 01 (or `python -m src.clean`) first.")
    hourly = pd.read_csv(f_h, parse_dates=["hour_utc"])
    weather = pd.read_csv(f_w, parse_dates=["hour_utc"])
    return hourly, weather


def load_daily(paths):
    """Return (hourly, weather, city_hourly, daily) built from the cleaned interim files."""
    hourly, weather = load_clean(paths)
    city_hourly = F.city_hourly_pm25(hourly)
    daily = F.build_daily_table(F.daily_pm25(city_hourly), F.daily_weather(weather))
    return hourly, weather, city_hourly, daily
