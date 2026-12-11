"""Step 3 - from clean hourly tables to daily city tables and model features.

Key decisions (all explained in the report):
* City PM2.5 per hour = median over the city's stations (robust to one bad sensor).
* A city-day needs >= MIN_HOURS_PER_DAY valid hours, otherwise it is missing, not
  "the mean of whatever hours happened to exist".
* Days are LOCAL days (Asia/Almaty zone), so the 2024-03-01 UTC+6 -> UTC+5 change
  does not shift days; weather and pollution are both joined in UTC first.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C

WX_BASE = ["temp_mean", "temp_range", "rh_mean", "precip_sum", "pressure_mean",
           "wind_mean", "wind_u_mean", "wind_v_mean", "cloud_mean", "calm_clear_night_hours"]
WX_OPTIONAL = ["blh_mean", "t850_minus_t2m"]


def add_local(df: pd.DataFrame, col: str = "hour_utc") -> pd.DataFrame:
    local = df[col].dt.tz_convert(C.LOCAL_TZ)
    df = df.copy()
    df["date"] = local.dt.tz_localize(None).dt.normalize()
    df["hour_local"] = local.dt.hour
    return df


def city_hourly_pm25(hourly: pd.DataFrame) -> pd.DataFrame:
    pm = hourly[(hourly["parameter"] == "pm25")].dropna(subset=["value"])
    ch = (pm.groupby(["city", "hour_utc"])
            .agg(pm25=("value", "median"), n_stations=("value", "size"))
            .reset_index())
    return add_local(ch)


def daily_pm25(city_hourly: pd.DataFrame) -> pd.DataFrame:
    daily = (city_hourly.groupby(["city", "date"])
             .agg(pm25_mean=("pm25", "mean"), pm25_max_hour=("pm25", "max"),
                  n_hours=("pm25", "size"), n_stations=("n_stations", "median"))
             .reset_index())
    daily.loc[daily["n_hours"] < C.MIN_HOURS_PER_DAY, ["pm25_mean", "pm25_max_hour"]] = np.nan
    return daily


def daily_weather(weather: pd.DataFrame) -> pd.DataFrame:
    w = add_local(weather)
    night = (w["hour_local"] >= 22) | (w["hour_local"] <= 5)
    w["calm_clear_night_hour"] = (night & (w["wind_speed_10m"] < 1.5)
                                  & (w["cloud_cover"] < 30)).astype(int)
    w["low_wind_hour"] = (w["wind_speed_10m"] < 2.0).astype(int)
    agg = dict(
        temp_mean=("temperature_2m", "mean"), temp_min=("temperature_2m", "min"),
        temp_max=("temperature_2m", "max"), rh_mean=("relative_humidity_2m", "mean"),
        precip_sum=("precipitation", "sum"), pressure_mean=("surface_pressure", "mean"),
        wind_mean=("wind_speed_10m", "mean"), wind_u_mean=("wind_u", "mean"),
        wind_v_mean=("wind_v", "mean"), cloud_mean=("cloud_cover", "mean"),
        low_wind_hours=("low_wind_hour", "sum"),
        calm_clear_night_hours=("calm_clear_night_hour", "sum"),
        n_hours_weather=("temperature_2m", "count"),
    )
    if "snowfall" in w:
        agg["snowfall_sum"] = ("snowfall", "sum")
    if "shortwave_radiation" in w:
        agg["radiation_mean"] = ("shortwave_radiation", "mean")
    if "boundary_layer_height" in w:
        agg["blh_mean"] = ("boundary_layer_height", "mean")
        agg["blh_min"] = ("boundary_layer_height", "min")
    if "temperature_850hPa" in w:
        w["t850_minus_t2m"] = w["temperature_850hPa"] - w["temperature_2m"]
        agg["t850_minus_t2m"] = ("t850_minus_t2m", "mean")
    out = w.groupby(["city", "date"]).agg(**agg).reset_index()
    out["temp_range"] = out["temp_max"] - out["temp_min"]
    out["wind_dir_deg"] = (np.degrees(np.arctan2(-out["wind_u_mean"], -out["wind_v_mean"])) % 360)
    # a weather day with too few valid hours is missing, not "the mean of what exists"
    short = out["n_hours_weather"] < C.MIN_HOURS_PER_DAY
    value_cols = [c for c in out.columns if c not in ("city", "date", "n_hours_weather")]
    out.loc[short, value_cols] = np.nan
    return out


def build_daily_table(daily_pm: pd.DataFrame, daily_w: pd.DataFrame) -> pd.DataFrame:
    d = daily_w.merge(daily_pm, on=["city", "date"], how="left")
    d["year"] = d["date"].dt.year
    d["month"] = d["date"].dt.month
    d["dow"] = d["date"].dt.dayofweek
    d["is_weekend"] = d["dow"] >= 5
    d["is_heating"] = d["month"].isin(C.HEATING_MONTHS)
    d["season"] = np.where(d["is_heating"], "Heating (Oct-Apr)", "Non-heating (May-Sep)")
    has = d["pm25_mean"].notna()
    d["exceeds_who"] = (d["pm25_mean"] > C.WHO_24H).astype(float).where(has)
    d["exceeds_usg"] = (d["pm25_mean"] >= C.USG_THRESHOLD).astype(float).where(has)
    d["log_pm25"] = np.log(d["pm25_mean"].where(d["pm25_mean"] > 0))
    return d.sort_values(["city", "date"]).reset_index(drop=True)


def available_wx(df: pd.DataFrame) -> list[str]:
    return [c for c in WX_BASE + WX_OPTIONAL if c in df.columns]


def build_model_table(daily: pd.DataFrame) -> pd.DataFrame:
    """One row per city-day t with everything known at day t plus the target PM2.5(t+1).

    ``next_*`` columns hold the weather of day t+1. In a real service these would
    come from a weather *forecast*; here they come from ERA5 reanalysis, which is
    more accurate than a forecast, so skill with ``next_*`` is an optimistic upper
    bound. This is stated as a limitation in the report.
    """
    wx = available_wx(daily)
    frames = []
    for city, g in daily.groupby("city"):
        g = g.set_index("date").sort_index()
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        g["city"] = city
        m = pd.DataFrame(index=g.index)
        m["city"] = city
        m["pm25_t"] = g["pm25_mean"]
        m["pm25_lag1"] = g["pm25_mean"].shift(1)
        m["pm25_lag2"] = g["pm25_mean"].shift(2)
        m["pm25_roll7"] = g["pm25_mean"].rolling(7, min_periods=4).mean()
        m["y_next"] = g["pm25_mean"].shift(-1)
        m["month_sin"] = np.sin(2 * np.pi * g.index.month / 12)
        m["month_cos"] = np.cos(2 * np.pi * g.index.month / 12)
        m["is_weekend_next"] = ((g.index.dayofweek + 1) % 7 >= 5).astype(int)
        m["is_heating_next"] = pd.Series(g.index + pd.Timedelta(days=1), index=g.index).dt.month.isin(
            C.HEATING_MONTHS).astype(int)
        for c in wx:
            m[f"wx_{c}"] = g[c]
            m[f"next_{c}"] = g[c].shift(-1)
        m["next_pressure_change"] = g["pressure_mean"].shift(-1) - g["pressure_mean"]
        m["wx_pressure_change"] = g["pressure_mean"] - g["pressure_mean"].shift(1)
        frames.append(m)
    out = pd.concat(frames).rename_axis("date").reset_index()
    for city in list(C.CITIES)[1:]:
        out[f"city_{city}"] = (out["city"] == city).astype(int)
    return out


def model_feature_sets(table: pd.DataFrame) -> dict[str, list[str]]:
    wx = available_wx(table.rename(columns=lambda c: c.replace("next_", "")))
    city_cols = [c for c in table.columns if c.startswith("city_")]
    cal = ["month_sin", "month_cos", "is_weekend_next", "is_heating_next"] + city_cols
    hist = ["pm25_t", "pm25_lag1", "pm25_lag2", "pm25_roll7"]
    nxt = [f"next_{c}" for c in wx if f"next_{c}" in table.columns] + ["next_pressure_change"]
    return {"history": cal + hist, "history+weather": cal + hist + nxt}
