"""Step 2 - wrangling: raw OpenAQ + raw Open-Meteo files -> clean hourly tables.

Every problem the code finds is written to reports/cleaning_log.md together with
what was done about it and how many rows were affected. That log *is* the
"what was wrong and what I did" documentation required by the assignment, and it
is regenerated from the real data on every run, so the numbers in your report
always match the data.

    python -m src.clean
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C

HOUR = pd.Timedelta(hours=1)

_RENAME = {
    "date.utc": "datetime", "datetime_utc": "datetime", "utc": "datetime",
    "unit": "units", "lng": "lon", "longitude": "lon", "latitude": "lat",
    "locationid": "location_id", "sensorid": "sensor_id", "location_name": "location",
}


# --------------------------------------------------------------------------- log
@dataclass
class CleaningLog:
    rows: list = field(default_factory=list)

    def add(self, dataset, issue, action, n_affected, n_before=None, n_after=None, note=""):
        self.rows.append(dict(
            dataset=dataset, issue=issue, action=action, n_affected=int(n_affected),
            n_before=None if n_before is None else int(n_before),
            n_after=None if n_after is None else int(n_after), note=note))

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows)

    def to_markdown(self, title="Cleaning log") -> str:
        lines = [f"# {title}", "",
                 "Generated automatically by `src/clean.py` from the raw files. "
                 "Each row is one problem found in the raw data and what was done about it.", ""]
        df = self.frame()
        if df.empty:
            return "\n".join(lines)
        for dataset, g in df.groupby("dataset", sort=False):
            lines += [f"## {dataset}", "",
                      "| # | Problem found | What was done | Rows affected | Rows before -> after |",
                      "|---|---|---|---:|---|"]
            for i, r in enumerate(g.itertuples(), 1):
                ba = "" if pd.isna(r.n_before) else f"{int(r.n_before):,} -> {int(r.n_after):,}"
                lines.append(f"| {i} | {r.issue} | {r.action} | {r.n_affected:,} | {ba} |")
            notes = [f"- **{r.issue.split('(')[0].strip()}**: {r.note}" for r in g.itertuples() if r.note]
            if notes:
                lines += ["", "Notes:", *notes]
            lines.append("")
        return "\n".join(lines)

    def save(self, md_path: Path, json_path: Path):
        md_path.write_text(self.to_markdown(), encoding="utf-8")
        json_path.write_text(json.dumps(self.rows, indent=1, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------- OpenAQ raw
def read_openaq_raw(raw_dir: Path, log: CleaningLog) -> pd.DataFrame:
    """Read every daily csv.gz as *strings* so that nothing is silently coerced."""
    ds = "OpenAQ measurements"
    files = sorted(Path(raw_dir).rglob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(
            f"No *.csv.gz files under {raw_dir}. Run `python -m src.fetch_openaq` first "
            "(or `python -m src.synth` for a dry run).")
    frames, empty, failed = [], 0, 0
    for f in files:
        try:
            df = pd.read_csv(f, dtype=str, keep_default_na=False)
        except pd.errors.EmptyDataError:
            empty += 1
            continue
        except Exception:
            failed += 1
            continue
        df.columns = [c.strip().lower() for c in df.columns]
        df = df.rename(columns=_RENAME)
        df["source_file"] = f.name
        frames.append(df)
    raw = pd.concat(frames, ignore_index=True)
    log.add(ds, f"Daily files read: {len(files):,}; completely empty or unreadable files",
            "Skipped (nothing to read)", empty + failed, len(files), len(files) - empty - failed)
    return raw


def _norm_units(s: pd.Series) -> pd.Series:
    return (s.fillna("").str.lower().str.replace("µ", "u", regex=False)
            .str.replace("μ", "u", regex=False).str.replace("³", "3", regex=False)
            .str.strip())


def _flag_runs(hourly: pd.DataFrame, min_len: int) -> pd.Series:
    """True where a value repeats for >= min_len *consecutive* hours (same sensor)."""
    g = hourly["location_id"].astype(str) + "|" + hourly["parameter"]
    same_group = g.eq(g.shift())
    consecutive = (hourly["hour_utc"] - hourly["hour_utc"].shift()).eq(HOUR)
    same_val = hourly["value"].eq(hourly["value"].shift())
    new_run = ~(same_group & consecutive & same_val)
    run_id = new_run.cumsum()
    run_len = hourly.groupby(run_id)["value"].transform("size")
    return (run_len >= min_len) & hourly["value"].notna() & (hourly["value"] > 0)


def clean_openaq(raw: pd.DataFrame, stations: pd.DataFrame, log: CleaningLog) -> pd.DataFrame:
    ds = "OpenAQ measurements"
    df = raw.copy()
    for col, default in (("sensor_id", "NA"), ("units", ""), ("lat", np.nan), ("lon", np.nan)):
        if col not in df:
            df[col] = default
    df["sensor_id"] = df["sensor_id"].replace("", "NA").fillna("NA")
    n0 = len(df)
    log.add(ds, "Raw rows loaded (all pollutants, all stations)", "-", 0, n0, n0)

    # 1. non-numeric values --------------------------------------------------
    v = pd.to_numeric(df["value"], errors="coerce")
    bad = v.isna()
    n = len(df)
    df = df.loc[~bad].copy()
    df["value"] = v[~bad]
    log.add(ds, "Values that are not numbers (e.g. 'N/A', empty string)",
            "Removed", bad.sum(), n, len(df))

    df["location_id"] = pd.to_numeric(df["location_id"], errors="coerce")
    df = df.dropna(subset=["location_id"]).copy()
    df["location_id"] = df["location_id"].astype(int)

    # 2. timestamps ---------------------------------------------------------
    offsets = df["datetime"].str.extract(r"([+-]\d{2}:?\d{2}|Z)$")[0].fillna("none")
    offset_counts = offsets.value_counts()
    ts = pd.to_datetime(df["datetime"], utc=True, errors="coerce", format="ISO8601")
    unparsable = ts.isna()
    n = len(df)
    df = df.loc[~unparsable].copy()
    df["datetime_utc"] = ts[~unparsable]
    mixed = len(offset_counts) > 1
    log.add(ds,
            "Timestamps are local time with a UTC offset, and the offset is not constant"
            if mixed else "Timestamps carry a UTC offset",
            "Parsed each string with its own offset and converted to UTC. Local time is rebuilt "
            f"later with the IANA zone {C.LOCAL_TZ} (UTC+6 -> UTC+5 on 2024-03-01)",
            int((offsets != "+00:00").sum()), n, len(df),
            note="offsets seen: " + ", ".join(f"{k} ({v:,})" for k, v in offset_counts.items())
                 + f"; unparsable timestamps removed: {int(unparsable.sum())}")

    # 3. pollutant and unit filter -------------------------------------------
    df["parameter"] = df["parameter"].str.lower().str.strip()
    keep_param = df["parameter"].isin(["pm25", "pm10"])
    other = df.loc[~keep_param, "parameter"].value_counts()
    n = len(df)
    df = df.loc[keep_param].copy()
    log.add(ds, "Other pollutants share the same files (e.g. no2, o3)",
            "Dropped: this project is about particulate matter", other.sum(), n, len(df),
            note=", ".join(f"{k}: {v:,}" for k, v in other.items()) if len(other) else "")
    units = _norm_units(df["units"])
    if (units != "").any():
        wrong_unit = (units != "") & (units != "ug/m3")
        n = len(df)
        df = df.loc[~wrong_unit].copy()
        log.add(ds, "PM readings in units other than ug/m3", "Dropped (not comparable)",
                wrong_unit.sum(), n, len(df))

    # 4. duplicates ------------------------------------------------------------
    key = ["location_id", "sensor_id", "parameter", "datetime_utc"]
    exact = df.duplicated(subset=key + ["value"], keep="first")
    n = len(df)
    df = df.loc[~exact].copy()
    log.add(ds, "Exact duplicate rows (same station, sensor, time and value)",
            "Kept one copy", exact.sum(), n, len(df))
    nun = df.groupby(key)["value"].transform("nunique")
    conflicts = df.loc[nun > 1].groupby(key).ngroups if (nun > 1).any() else 0
    n = len(df)
    df = df.groupby(key, as_index=False).agg(value=("value", "median"),
                                             lat=("lat", "first"), lon=("lon", "first"))
    log.add(ds, "Same station, sensor and time reported twice with different values "
                "(files patched after the fact)",
            "Replaced by the median of the reported values", conflicts, n, len(df))

    # 5. impossible values -----------------------------------------------------
    cap = np.where(df["parameter"].eq("pm25"), C.PM25_MAX_PLAUSIBLE, 2 * C.PM25_MAX_PLAUSIBLE)
    sentinel = df["value"] <= -900
    negative = (df["value"] < 0) & ~sentinel
    too_high = df["value"] > cap
    zeros = df["value"].eq(0)
    df.loc[sentinel | negative | too_high, "value"] = np.nan
    log.add(ds, "Sentinel codes such as -999", "Set to missing", sentinel.sum())
    log.add(ds, "Negative concentrations (physically impossible; sensor offset error)",
            "Set to missing", negative.sum())
    log.add(ds, f"Implausibly high values (> {C.PM25_MAX_PLAUSIBLE:.0f} ug/m3 for PM2.5; sensor saturation)",
            "Set to missing", too_high.sum())
    log.add(ds, "Exact zeros (can be a sensor floor rather than real air)",
            "Kept, only counted", zeros.sum(),
            note="zeros are valid for low-resolution reference monitors in clean air")

    # 6. hourly regularisation ---------------------------------------------------
    df["hour_utc"] = df["datetime_utc"].dt.floor("h")
    n = len(df)
    hourly = (df.groupby(["location_id", "parameter", "hour_utc"], as_index=False)
                .agg(value=("value", "mean"), n_obs=("value", "count")))
    log.add(ds, "Some sensors report every 5-10 minutes, others hourly",
            "Aggregated everything to hourly means (n_obs keeps the number of readings)",
            int((hourly["n_obs"] > 1).sum()), n, len(hourly),
            note="timestamp convention (start vs end of the hour) differs between providers "
                 "and is not corrected; see limitations in the README")
    hourly["value"] = hourly["value"].round(2)
    hourly = hourly.sort_values(["location_id", "parameter", "hour_utc"]).reset_index(drop=True)

    # 7. stuck sensors and isolated spikes --------------------------------------------
    stuck = _flag_runs(hourly, C.STUCK_HOURS)
    sens = {k: int(_flag_runs(hourly, k).sum()) for k in (6, 8, 12, 24)}
    g = hourly.groupby(["location_id", "parameter"])
    prev = g["value"].shift(1).where((hourly["hour_utc"] - g["hour_utc"].shift(1)).eq(HOUR))
    nxt = g["value"].shift(-1).where((g["hour_utc"].shift(-1) - hourly["hour_utc"]).eq(HOUR))
    spike = ((hourly["value"] > C.SPIKE_MIN_VALUE) & prev.notna() & nxt.notna()
             & (hourly["value"] > C.SPIKE_RATIO * np.maximum(prev, nxt)))
    hourly["value_raw_hourly"] = hourly["value"]
    hourly["flag_stuck"] = stuck
    hourly["flag_spike"] = spike
    hourly.loc[stuck | spike, "value"] = np.nan
    log.add(ds, f"Stuck sensors: the same value for >= {C.STUCK_HOURS} consecutive hours",
            "Set to missing", stuck.sum(),
            note="sensitivity of the threshold (hours -> flagged readings): "
                 + ", ".join(f"{k} h -> {v:,}" for k, v in sens.items()))
    log.add(ds, f"Isolated one-hour spikes (> {C.SPIKE_MIN_VALUE:.0f} ug/m3 and "
                f">{C.SPIKE_RATIO:.0f}x both neighbouring hours)",
            "Set to missing; sustained pollution episodes are kept", spike.sum(),
            note="the rule needs both neighbours, so real multi-hour smog episodes are not touched")

    # 8. attach station metadata, drop unknown / unselected stations ----------------
    st = stations.copy()
    st["selected"] = st["selected"].astype(str).str.lower().isin(["true", "1", "yes"])
    st = st.loc[st["selected"], ["location_id", "city", "name", "provider", "lat", "lon"]]
    st = st.rename(columns={"lat": "station_lat", "lon": "station_lon"})
    n = len(hourly)
    hourly = hourly.merge(st, on="location_id", how="inner")
    log.add(ds, "Files of stations that are not in stations.csv with selected == True",
            "Dropped", n - len(hourly), n, len(hourly))

    # 9. stations with too little usable data -----------------------------------------
    pm = hourly[hourly["parameter"] == "pm25"].copy()
    pm["date"] = pm["hour_utc"].dt.tz_convert(C.LOCAL_TZ).dt.tz_localize(None).dt.normalize()
    days = (pm.dropna(subset=["value"]).groupby(["location_id", "date"]).size()
              .ge(C.MIN_HOURS_PER_DAY).groupby("location_id").sum())
    poor = [loc for loc in hourly["location_id"].unique() if days.get(loc, 0) < C.MIN_VALID_DAYS_PER_STATION]
    n = len(hourly)
    hourly = hourly[~hourly["location_id"].isin(poor)].copy()
    log.add(ds, f"Stations with fewer than {C.MIN_VALID_DAYS_PER_STATION} days that have "
                f">= {C.MIN_HOURS_PER_DAY} valid PM2.5 hours",
            "Dropped the whole station", n - len(hourly), n, len(hourly),
            note=("dropped location ids: " + ", ".join(map(str, poor))) if poor else "none dropped")
    return hourly.reset_index(drop=True)


def station_summary(hourly: pd.DataFrame) -> pd.DataFrame:
    pm = hourly[hourly["parameter"] == "pm25"].copy()
    pm["date"] = pm["hour_utc"].dt.tz_convert(C.LOCAL_TZ).dt.tz_localize(None).dt.normalize()
    rows = []
    for (loc, city, name, provider), g in pm.groupby(["location_id", "city", "name", "provider"]):
        valid = g.dropna(subset=["value"])
        daily = valid.groupby("date")["value"].agg(["mean", "size"])
        daily = daily[daily["size"] >= C.MIN_HOURS_PER_DAY]
        rows.append(dict(
            location_id=loc, city=city, name=name, provider=provider,
            lat=g["station_lat"].iloc[0], lon=g["station_lon"].iloc[0],
            first_hour=valid["hour_utc"].min(), last_hour=valid["hour_utc"].max(),
            valid_hours=len(valid), valid_days=len(daily),
            mean_pm25=daily["mean"].mean(), median_pm25=daily["mean"].median(),
            share_days_over_who=(daily["mean"] > C.WHO_24H).mean() if len(daily) else np.nan,
            share_flagged=(g["flag_stuck"] | g["flag_spike"]).mean()))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------- weather
def read_weather_raw(raw_dir: Path) -> pd.DataFrame:
    files = sorted(Path(raw_dir).glob("weather_*_*.json"))
    if not files:
        raise FileNotFoundError(
            f"No weather_*.json under {raw_dir}. Run `python -m src.fetch_weather` first.")
    frames = []
    for f in files:
        city = f.stem.split("_")[1]
        payload = json.loads(f.read_text(encoding="utf-8"))
        df = pd.DataFrame(payload.get("hourly") or {})
        df["city"] = city
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


CONTINUOUS = ["temperature_2m", "relative_humidity_2m", "dew_point_2m", "surface_pressure",
              "cloud_cover", "wind_speed_10m", "wind_gusts_10m", "shortwave_radiation",
              "boundary_layer_height", "temperature_850hPa", "temperature_925hPa"]


def clean_weather(raw: pd.DataFrame, log: CleaningLog, max_gap_hours: int = 3) -> pd.DataFrame:
    ds = "Open-Meteo weather (ERA5)"
    df = raw.copy()
    df["hour_utc"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    n = len(df)
    log.add(ds, "Raw hourly rows loaded (all cities)", "-", 0, n, n)
    df = df.dropna(subset=["hour_utc"]).drop(columns=["time"])
    dup = df.duplicated(subset=["city", "hour_utc"], keep="first")
    n = len(df)
    df = df.loc[~dup]
    log.add(ds, "Duplicate hours (city, timestamp)", "Kept first", dup.sum(), n, len(df))

    present = [c for c in CONTINUOUS if c in df.columns]
    for c in present + ["precipitation", "snowfall", "wind_direction_10m"]:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # range checks
    rules = {
        "relative_humidity_2m": (0, 100, "clip"),
        "cloud_cover": (0, 100, "clip"),
        "temperature_2m": (-60, 55, "nan"),
        "surface_pressure": (600, 1100, "nan"),
        "wind_speed_10m": (0, 60, "nan"),
    }
    for col, (lo, hi, how) in rules.items():
        if col not in df:
            continue
        out = (df[col] < lo) | (df[col] > hi)
        if how == "clip":
            df[col] = df[col].clip(lo, hi)
        else:
            df.loc[out, col] = np.nan
        log.add(ds, f"{col} outside [{lo}, {hi}] (physically impossible)",
                "Clipped to the valid range" if how == "clip" else "Set to missing", out.sum())

    # wind direction is circular: convert to u/v components *before* any interpolation
    ws = df["wind_speed_10m"]
    wd = np.deg2rad(df["wind_direction_10m"])
    df["wind_u"] = -ws * np.sin(wd)  # eastward flow component (direction is where wind comes FROM)
    df["wind_v"] = -ws * np.cos(wd)  # northward flow component
    log.add(ds, "Wind direction is an angle (359 deg and 1 deg are neighbours); averaging it is wrong",
            "Converted to u/v flow components, which can be averaged", len(df))

    # regular hourly grid per city, then fill short gaps
    out = []
    total_missing = {}
    for city, g in df.groupby("city"):
        g = g.sort_values("hour_utc").set_index("hour_utc")
        full = pd.date_range(g.index.min(), g.index.max(), freq="h", tz="UTC")
        g = g.reindex(full)
        g["city"] = city
        out.append(g)
    df = pd.concat(out)
    df.index.name = "hour_utc"
    fill_cols = present + ["wind_u", "wind_v"]
    for c in fill_cols:
        total_missing[c] = int(df[c].isna().sum())
    filled = 0
    for city, idx in df.groupby("city").groups.items():
        sub = df.loc[idx, fill_cols]
        interp = sub.interpolate(method="time", limit=max_gap_hours, limit_area="inside")
        filled += int(sub.isna().sum().sum() - interp.isna().sum().sum())
        df.loc[idx, fill_cols] = interp
    miss_txt = ", ".join(f"{k}: {v}" for k, v in total_missing.items() if v)
    log.add(ds, "Missing hourly values (nulls or missing hours)",
            f"Linear interpolation for gaps up to {max_gap_hours} h; longer gaps stay missing",
            sum(total_missing.values()),
            note=("missing before filling -> " + miss_txt) if miss_txt else "no missing values found")
    log.add(ds, "Values actually filled by interpolation", "-", filled)
    return df.reset_index()


# -------------------------------------------------------------------------- main
def run(data_dir=None) -> dict:
    paths = C.get_paths(data_dir)
    log = CleaningLog()
    stations = pd.read_csv(paths.interim / "stations.csv")
    raw = read_openaq_raw(paths.raw_openaq, log)
    hourly = clean_openaq(raw, stations, log)
    summary = station_summary(hourly)
    weather = clean_weather(read_weather_raw(paths.raw_weather), log)

    hourly.to_csv(paths.interim / "openaq_hourly_clean.csv.gz", index=False)
    weather.to_csv(paths.interim / "weather_hourly_clean.csv.gz", index=False)
    summary.to_csv(paths.interim / "station_summary.csv", index=False)
    log.save(paths.reports / "cleaning_log.md", paths.reports / "cleaning_log.json")
    return dict(hourly=hourly, weather=weather, stations=summary, log=log, paths=paths)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args(argv)
    res = run(args.data_dir)
    print(res["log"].to_markdown())
    print(f"Saved to {res['paths'].interim} and {res['paths'].reports}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
