"""Synthetic raw data generator - ONLY for testing the pipeline offline.

It writes files that look like the real downloads (OpenAQ daily csv.gz files and
Open-Meteo JSON) *including realistic defects*: duplicates, -999 sentinels,
negative values, stuck sensors, isolated spikes, unit/parameter mix, sub-hourly
sensors, empty files, "N/A" strings, timezone offsets that change in 2024 ...

    python -m src.synth --data-dir data/synthetic

The numbers are invented. Nothing produced from this folder is a finding and it
must never be quoted in the report. Real data comes from fetch_openaq.py and
fetch_weather.py.
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CITIES, HEATING_MONTHS, LOCAL_TZ, get_paths

CLIM = {
    "Almaty": dict(t_mean=10.5, t_amp=13.5, p0=920.0, pm_base=20.0, wind=2.0),
    "Astana": dict(t_mean=3.5, t_amp=19.0, p0=985.0, pm_base=12.0, wind=4.2),
}

STATIONS = [
    dict(city="Almaty", location_id=9001, name="Synthetic Almaty Center", factor=1.00,
         params=("pm25", "pm10", "no2", "o3"), subhourly=False, header="std"),
    dict(city="Almaty", location_id=9002, name="Synthetic Almaty South", factor=1.25,
         params=("pm25", "pm10"), subhourly=True, header="std",
         stuck=[("2022-02-10", "2022-02-15"), ("2023-11-03", "2023-11-05")]),
    dict(city="Almaty", location_id=9003, name="Synthetic Almaty West", factor=0.80,
         params=("pm25",), subhourly=False, header="std", start="2022-07-01",
         gap=("2023-03-01", "2023-04-30")),
    dict(city="Astana", location_id=9101, name="Synthetic Astana Left Bank", factor=1.00,
         params=("pm25",), subhourly=False, header="std"),
    dict(city="Astana", location_id=9102, name="Synthetic Astana Right Bank", factor=1.15,
         params=("pm25", "pm10"), subhourly=False, header="alt"),
]


def _ar1(rng, n, phi, sigma):
    x = np.zeros(n)
    eps = rng.normal(0, sigma, n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + eps[i]
    return x


def _zscore(a):
    return (a - np.nanmean(a)) / (np.nanstd(a) + 1e-9)


def synth_city(city: str, idx_utc: pd.DatetimeIndex, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (weather_hourly, city_pm25_hourly) for one city, indexed by UTC hour."""
    c = CLIM[city]
    local = idx_utc.tz_convert(LOCAL_TZ)
    hour = local.hour.values
    doy = local.dayofyear.values
    local_naive = local.tz_localize(None)
    day_codes = (local_naive.normalize() - local_naive.normalize().min()).days.values
    n_days = int(day_codes.max()) + 1
    d = day_codes

    annual = -np.cos(2 * np.pi * (doy - 15) / 365.25)  # coldest mid-January
    t_day_noise = _ar1(rng, n_days, 0.75, 2.8)
    temp = (c["t_mean"] + c["t_amp"] * annual + t_day_noise[d]
            + 5.0 * np.sin(2 * np.pi * (hour - 9) / 24) + rng.normal(0, 0.6, len(idx_utc)))

    wind_day = np.exp(rng.normal(np.log(c["wind"]), 0.45, n_days))
    wind = wind_day[d] * np.exp(0.25 * np.sin(2 * np.pi * (hour - 9) / 24)
                                + rng.normal(0, 0.25, len(idx_utc)))
    wind_dir = (rng.uniform(0, 360, n_days)[d] + rng.normal(0, 25, len(idx_utc))) % 360

    press_day = c["p0"] + _ar1(rng, n_days, 0.8, 3.0)
    pressure = press_day[d] + rng.normal(0, 0.3, len(idx_utc))

    cloud_day = np.clip(rng.beta(0.8, 0.9, n_days) * 100, 0, 100)
    cloud = np.clip(cloud_day[d] + rng.normal(0, 8, len(idx_utc)), 0, 100)

    wet_day = rng.random(n_days) < (0.16 + 0.06 * (np.abs(np.sin(np.pi * np.arange(n_days) / 365.25))))
    precip = np.where(wet_day[d] & (rng.random(len(idx_utc)) < 0.35),
                      rng.gamma(1.2, 0.8, len(idx_utc)), 0.0)
    snowfall = np.where(temp < 0, precip * 0.7, 0.0)

    rh = np.clip(70 - 1.5 * (temp - c["t_mean"]) * 0.2 + 0.25 * (cloud - 50)
                 + rng.normal(0, 6, len(idx_utc)), 8, 100.4)  # >100 is injected on purpose
    dew = temp - (100 - np.minimum(rh, 100)) / 5.0
    sw = np.clip(900 * np.sin(np.pi * (hour - 6) / 13.0), 0, None) * (1 - 0.7 * cloud / 100)

    # stagnation (inversion-like) latent factor at daily level
    wind_d_mean = pd.Series(wind).groupby(d).mean().values
    press_d_mean = pd.Series(pressure).groupby(d).mean().values
    cloud_d_mean = pd.Series(cloud).groupby(d).mean().values
    temp_d_mean = pd.Series(temp).groupby(d).mean().values
    precip_d_sum = pd.Series(precip).groupby(d).sum().values
    stag = (-0.6 * _zscore(wind_d_mean) + 0.35 * _zscore(press_d_mean)
            - 0.25 * _zscore(cloud_d_mean) + 0.4 * _ar1(rng, n_days, 0.7, 0.5))
    is_heat_day = np.isin(local_naive.month.values, HEATING_MONTHS)
    heat_d = pd.Series(is_heat_day.astype(float)).groupby(d).mean().values

    lp = (np.log(c["pm_base"]) + 0.85 * heat_d - 0.45 * _zscore(temp_d_mean)
          + 0.35 * stag - 0.30 * (precip_d_sum > 1.0) + _ar1(rng, n_days, 0.70, 0.30))
    hf = np.exp(0.25 * np.cos(2 * np.pi * (hour - 20) / 24) + 0.10 * np.cos(2 * np.pi * (hour - 8) / 12))
    pm25_city = np.exp(lp[d]) * hf * np.exp(rng.normal(0, 0.10, len(idx_utc)))

    blh = 80 + 1400 * np.clip(np.sin(np.pi * (hour - 7) / 12.0), 0, None) * np.exp(-0.5 * stag[d]) \
        + rng.normal(0, 20, len(idx_utc))
    t850 = temp - 6.0 + 3.0 * np.clip(stag[d], 0, None) + rng.normal(0, 0.8, len(idx_utc))

    weather = pd.DataFrame({
        "time": idx_utc.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M"),
        "temperature_2m": temp.round(1),
        "relative_humidity_2m": rh.round(0),
        "dew_point_2m": dew.round(1),
        "precipitation": precip.round(2),
        "snowfall": snowfall.round(2),
        "surface_pressure": pressure.round(1),
        "cloud_cover": cloud.round(0),
        "wind_speed_10m": wind.round(1),
        "wind_direction_10m": wind_dir.round(0),
        "wind_gusts_10m": (wind * 1.6).round(1),
        "shortwave_radiation": sw.round(0),
        "boundary_layer_height": blh.round(0),
        "temperature_850hPa": t850.round(1),
    })
    # defect: a few missing hours (the real API is gap-free, but we want to test gap handling)
    for col in ("temperature_2m", "wind_speed_10m", "surface_pressure"):
        miss = rng.choice(len(weather), size=15, replace=False)
        weather.loc[miss, col] = np.nan
    pm = pd.DataFrame({"pm25_city": pm25_city}, index=idx_utc)
    return weather, pm


def _fmt_dt_local(ts_utc: pd.Series) -> pd.Series:
    loc = ts_utc.dt.tz_convert(LOCAL_TZ)
    s = loc.dt.strftime("%Y-%m-%dT%H:%M:%S%z")
    return s.str.replace(r"(\d{2})(\d{2})$", r"\1:\2", regex=True)


def synth_station(st: dict, city_hourly: pd.DataFrame, rng) -> pd.DataFrame:
    """Narrow-format raw rows for one station, with defects injected."""
    base = city_hourly["pm25_city"] * st["factor"] * np.exp(rng.normal(0, 0.08, len(city_hourly)))
    base = base.copy()
    start = pd.Timestamp(st.get("start", city_hourly.index.min()), tz="UTC") \
        if "start" in st else city_hourly.index.min()
    base = base[base.index >= start]
    if "gap" in st:
        g0, g1 = (pd.Timestamp(x, tz="UTC") for x in st["gap"])
        base = base[(base.index < g0) | (base.index > g1)]
    # random missing hours and missing days
    keep = rng.random(len(base)) > 0.03
    base = base[keep]
    days = base.index.normalize().unique()
    out_days = rng.choice(days, size=max(1, int(0.02 * len(days))), replace=False)
    base = base[~base.index.normalize().isin(out_days)]

    frames = []
    for param in st["params"]:
        if param == "pm25":
            vals = base.copy()
            unit = "µg/m³"
        elif param == "pm10":
            vals = base * 1.8 * np.exp(rng.normal(0, 0.1, len(base)))
            unit = "µg/m³"
        elif param == "no2":
            vals = pd.Series(25 + 10 * np.sin(np.arange(len(base)) / 50.0)
                             + rng.normal(0, 4, len(base)), index=base.index).clip(lower=1)
            unit = "µg/m³"
        else:  # o3 in ppm: must be dropped by the unit filter
            vals = pd.Series(0.03 + rng.normal(0, 0.005, len(base)), index=base.index).clip(lower=0)
            unit = "ppm"
        if st["subhourly"]:
            # six 10-minute readings per hour
            parts = []
            for m in range(0, 60, 10):
                p = vals.copy()
                p.index = p.index + pd.Timedelta(minutes=m)
                p = p * np.exp(rng.normal(0, 0.05, len(p)))
                parts.append(p)
            vals = pd.concat(parts).sort_index()
        df = pd.DataFrame({
            "location_id": st["location_id"],
            "sensor_id": st["location_id"] * 10 + {"pm25": 1, "pm10": 2, "no2": 3, "o3": 4}[param],
            "location": st["name"],
            "ts": vals.index,
            "lat": CITIES[st["city"]]["lat"] + 0.01 * (st["location_id"] % 7),
            "lon": CITIES[st["city"]]["lon"] + 0.01 * (st["location_id"] % 5),
            "parameter": param,
            "units": unit,
            "value": vals.values.round(1 if param != "o3" else 4),
        })
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)

    # ---- defects (only on pm25 where it matters for the analysis) -----------
    is_pm25 = df["parameter"].eq("pm25").values
    idx_pm = np.flatnonzero(is_pm25)
    n_pm = len(idx_pm)
    df["value"] = df["value"].astype(object)

    for stuck_from, stuck_to in st.get("stuck", []):
        a, b = pd.Timestamp(stuck_from, tz="UTC"), pd.Timestamp(stuck_to, tz="UTC")
        m = is_pm25 & (df["ts"] >= a).values & (df["ts"] < b).values
        df.loc[m, "value"] = 37.4

    pick = lambda frac: rng.choice(idx_pm, size=max(1, int(frac * n_pm)), replace=False)  # noqa: E731
    df.loc[pick(0.002), "value"] = -999
    neg = pick(0.003)
    df.loc[neg, "value"] = -rng.integers(1, 4, size=len(neg)).astype(float)
    df.loc[pick(0.0005), "value"] = 5000.0
    na = pick(0.001)
    df.loc[na, "value"] = "N/A"
    # isolated 1-hour spikes
    sp = pick(0.0007)
    base_vals = pd.to_numeric(df.loc[sp, "value"], errors="coerce")
    df.loc[sp, "value"] = np.maximum(base_vals.fillna(30).values * 12, 400).round(1)

    # duplicates: exact copies and "patched" copies with a different value
    dup_exact = df.iloc[pick(0.005)]
    dup_patch = df.iloc[pick(0.003)].copy()
    dup_patch["value"] = pd.to_numeric(dup_patch["value"], errors="coerce").fillna(20) * 1.05
    df = pd.concat([df, dup_exact, dup_patch], ignore_index=True)
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    return df


def write_station(st: dict, df: pd.DataFrame, root: Path, rng) -> int:
    df = df.copy()
    ts = pd.to_datetime(df["ts"], utc=True)
    df["datetime"] = _fmt_dt_local(ts)
    local_day = ts.dt.tz_convert(LOCAL_TZ).dt.strftime("%Y%m%d")
    cols_std = ["location_id", "sensor_id", "location", "datetime", "lat", "lon",
                "parameter", "units", "value"]
    n_files = 0
    for day, g in df.groupby(local_day, sort=True):
        out = g[cols_std].copy()
        if st["header"] == "alt":  # different column order and names
            out = out.rename(columns={"units": "unit"})[
                ["datetime", "location_id", "sensor_id", "parameter", "value", "unit",
                 "lat", "lon", "location"]]
        y, m = day[:4], day[4:6]
        folder = root / f"locationid={st['location_id']}" / f"year={y}" / f"month={m}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"location-{st['location_id']}-{day}.csv.gz"
        if rng.random() < 0.0015:  # a few completely empty files
            with gzip.open(path, "wb") as fh:
                fh.write(b"")
        else:
            out.to_csv(path, index=False, compression="gzip")
        n_files += 1
    return n_files


def make_synthetic(data_dir=None, start="2021-01-01", end="2026-06-30", seed=42) -> dict:
    rng = np.random.default_rng(seed)
    paths = get_paths(data_dir)
    idx = pd.date_range(start, end, freq="h", tz="UTC")
    city_pm, summary = {}, {"files": 0}
    for city in CITIES:
        weather, pm = synth_city(city, idx, rng)
        city_pm[city] = pm
        years = pd.to_datetime(weather["time"]).dt.year
        for y, g in weather.groupby(years):
            hourly = {"time": g["time"].tolist()}
            for col in g.columns[1:]:
                hourly[col] = [None if pd.isna(v) else float(v) for v in g[col]]
            payload = {
                "latitude": CITIES[city]["lat"], "longitude": CITIES[city]["lon"],
                "timezone": "GMT",
                "hourly_units": {"time": "iso8601", "temperature_2m": "°C", "wind_speed_10m": "m/s"},
                "hourly": hourly,
            }
            (paths.raw_weather / f"weather_{city}_{y}.json").write_text(json.dumps(payload))
    for st in STATIONS:
        df = synth_station(st, city_pm[st["city"]], rng)
        summary["files"] += write_station(st, df, paths.raw_openaq, rng)
    stations = pd.DataFrame([dict(
        city=s["city"], location_id=s["location_id"], name=s["name"], provider="SYNTHETIC",
        owner="synthetic", is_monitor=True, is_mobile=False,
        lat=CITIES[s["city"]]["lat"], lon=CITIES[s["city"]]["lon"],
        first_utc=start, last_utc=end, has_pm25=True, n_sensors=len(s["params"]),
        licenses="synthetic - not real data", selected=True) for s in STATIONS])
    stations.loc[len(stations)] = dict(
        city="Almaty", location_id=9999, name="Synthetic mobile (not selected)",
        provider="SYNTHETIC", owner="synthetic", is_monitor=False, is_mobile=True,
        lat=43.2, lon=76.9, first_utc=start, last_utc=end, has_pm25=True, n_sensors=1,
        licenses="synthetic", selected=False)
    stations.to_csv(paths.interim / "stations.csv", index=False)
    (paths.data / "SYNTHETIC_DATA_README.txt").write_text(
        "Everything in this folder was generated by src/synth.py for pipeline tests.\n"
        "The numbers are invented. Do not use them in the report.\n")
    summary.update(stations=len(STATIONS), start=start, end=end)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default="data/synthetic")
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default="2026-06-30")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(argv)
    print(make_synthetic(a.data_dir, a.start, a.end, a.seed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
