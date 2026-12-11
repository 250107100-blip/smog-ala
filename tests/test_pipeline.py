"""Tests: unit tests for the tricky logic + one end-to-end run on synthetic data.

    python -m pytest -q
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src import clean as K
from src import config as C
from src import features as F
from src import stats_tests as S
from src import synth


# ---------------------------------------------------------------- unit tests
def _hourly(values, start="2023-01-01", loc=1, parameter="pm25"):
    idx = pd.date_range(start, periods=len(values), freq="h", tz="UTC")
    return pd.DataFrame(dict(location_id=loc, parameter=parameter, hour_utc=idx,
                             value=np.asarray(values, float)))


def test_stuck_runs_only_flag_long_consecutive_runs():
    vals = [10, 11, 12] + [37.4] * 8 + [13, 14] + [20.0] * 7 + [15]
    flags = K._flag_runs(_hourly(vals), min_len=8)
    assert flags.sum() == 8  # the 8-long run, not the 7-long one
    assert flags.iloc[3:11].all()


def test_stuck_runs_do_not_cross_gaps():
    h = _hourly([50.0] * 10)
    h = h.drop(index=[4]).reset_index(drop=True)  # a missing hour splits the run in two
    assert K._flag_runs(h, min_len=8).sum() == 0


def test_local_day_follows_timezone_change():
    # 19:00 UTC is 01:00 the next day in UTC+6 (before 2024-03-01) and 00:00 in UTC+5 (after)
    before = pd.DataFrame({"hour_utc": pd.to_datetime(["2024-01-15 19:00"], utc=True)})
    after = pd.DataFrame({"hour_utc": pd.to_datetime(["2024-06-15 19:00"], utc=True)})
    assert F.add_local(before)["date"].iloc[0] == pd.Timestamp("2024-01-16")
    assert F.add_local(after)["date"].iloc[0] == pd.Timestamp("2024-06-16")
    assert F.add_local(before)["hour_local"].iloc[0] == 1
    assert F.add_local(after)["hour_local"].iloc[0] == 0


def test_ols_hac_recovers_known_coefficients():
    rng = np.random.default_rng(0)
    n = 1500
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    y = 2.0 + 1.5 * x1 - 0.7 * x2 + rng.normal(scale=0.5, size=n)
    res = S.ols_hac(pd.DataFrame({"x1": x1, "x2": x2}), pd.Series(y))
    coef = res["table"].set_index("term")["coef"]
    assert coef["const"] == pytest.approx(2.0, abs=0.1)
    assert coef["x1"] == pytest.approx(1.5, abs=0.1)
    assert coef["x2"] == pytest.approx(-0.7, abs=0.1)
    assert res["r2"] > 0.8


def test_spearman_neff_is_more_conservative_for_autocorrelated_series():
    rng = np.random.default_rng(1)
    n = 400
    a = pd.Series(np.cumsum(rng.normal(size=n)))  # random walks: strongly autocorrelated
    b = pd.Series(np.cumsum(rng.normal(size=n)))
    r = S.spearman_neff(a, b)
    assert r["n_eff"] < n / 3
    assert r["p_adjusted"] >= r["p_naive"]


def test_cliffs_delta_extremes():
    assert S.cliffs_delta(np.arange(10, 20), np.arange(0, 10)) == pytest.approx(1.0)
    assert S.cliffs_delta(np.arange(0, 10), np.arange(10, 20)) == pytest.approx(-1.0)


def test_block_bootstrap_ci_contains_true_difference():
    rng = np.random.default_rng(2)
    labels = np.tile(np.r_[np.ones(30), np.zeros(30)], 12).astype(bool)
    values = np.where(labels, 50, 10) + rng.normal(scale=3, size=len(labels))
    lo, hi = S.block_bootstrap_median_diff(values, labels, block=10, n_boot=300)
    assert lo < 40 < hi


# ------------------------------------------------------------ end-to-end run
@pytest.fixture(scope="module")
def synthetic_run(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("synthetic")
    synth.make_synthetic(data_dir, start="2022-01-01", end="2024-06-30", seed=7)
    from src import run_pipeline
    return run_pipeline.run(data_dir, quick=True)


def test_cleaning_removes_injected_defects(synthetic_run):
    h = synthetic_run["hourly"]
    pm = h[h["parameter"] == "pm25"]
    assert (pm["value"].dropna() >= 0).all()
    assert pm["value"].max() <= C.PM25_MAX_PLAUSIBLE
    assert not pm.duplicated(["location_id", "hour_utc"]).any()
    assert pm["flag_stuck"].sum() > 0 and pm["flag_spike"].sum() > 0
    assert 9999 not in set(h["location_id"])  # the unselected mobile station is dropped


def test_cleaning_log_documents_the_problems(synthetic_run):
    log = synthetic_run["paths"].reports / "cleaning_log.md"
    text = log.read_text(encoding="utf-8")
    for phrase in ("Sentinel codes", "Stuck sensors", "Exact duplicate", "offset"):
        assert phrase in text


def test_daily_table_has_no_leakage_and_sane_values(synthetic_run):
    d = synthetic_run["daily"]
    assert d["pm25_mean"].dropna().between(0, 1000).all()
    mt = synthetic_run["model_table"]
    g = mt[mt["city"] == "Almaty"].set_index("date")
    # the target of day t must be the PM2.5 of day t+1, and lag1 the PM2.5 of day t-1
    t = pd.Timestamp("2023-03-10")
    assert g.loc[t, "y_next"] == pytest.approx(g.loc[t + pd.Timedelta(days=1), "pm25_t"])
    assert g.loc[t, "pm25_lag1"] == pytest.approx(g.loc[t - pd.Timedelta(days=1), "pm25_t"])


def test_forecast_uses_time_ordered_split(synthetic_run):
    p = synthetic_run["model"]["predictions"]
    last = lambda s: p.loc[p["split"] == s, "date"].max()  # noqa: E731
    first = lambda s: p.loc[p["split"] == s, "date"].min()  # noqa: E731
    assert last("train") < first("valid") <= last("valid") < first("test")


def test_weather_models_beat_baselines_on_synthetic_truth(synthetic_run):
    # synthetic PM2.5 is built from weather, so weather must help; this checks the plumbing
    s = synthetic_run["model"]["scores"]
    a = s[s["scope"] == "all cities"].set_index("model")["mae"]
    assert a["ridge_weather"] < a["persistence"]
    assert a["gbm_weather"] < a["climatology"]


def test_dashboard_exports_exist_and_are_tidy(synthetic_run):
    p = synthetic_run["paths"].processed
    for name in ("dashboard_daily", "dashboard_hourly_profile", "dashboard_stations",
                 "dashboard_forecast", "dashboard_forecast_scores"):
        df = pd.read_csv(p / f"{name}.csv")
        assert len(df) > 0
    d = pd.read_csv(p / "dashboard_daily.csv", parse_dates=["date"])
    assert {"date", "city", "pm25_mean", "aqi_category", "season"} <= set(d.columns)
    assert len(synthetic_run["figures"]) >= 8
