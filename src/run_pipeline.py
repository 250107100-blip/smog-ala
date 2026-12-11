"""Run the whole analysis from the raw files to figures, tables and dashboard data.

    python -m src.run_pipeline                       # real data in ./data
    python -m src.run_pipeline --data-dir data/synthetic --quick   # offline dry run

Order: clean -> daily features -> statistics -> forecast model -> figures ->
dashboard exports -> reports/results_summary.md.  Nothing is hard-coded: every number
in the summary is read from the tables produced by this run.
"""
from __future__ import annotations

import argparse
import warnings

import numpy as np
import pandas as pd

from . import clean as K
from . import config as C
from . import features as F
from . import model as M
from . import plots as P
from . import stats_tests as S

EPA_BREAKS = [0, 9.1, 35.5, 55.5, 125.5, 225.5, np.inf]
EPA_LABELS = ["Good", "Moderate", "Unhealthy for sensitive groups", "Unhealthy",
              "Very unhealthy", "Hazardous"]
CORR_FEATURES = ["temp_mean", "wind_mean", "pressure_mean", "cloud_mean", "precip_sum",
                 "calm_clear_night_hours", "blh_mean", "t850_minus_t2m"]


def _load_clean(paths):
    hourly = pd.read_csv(paths.interim / "openaq_hourly_clean.csv.gz", parse_dates=["hour_utc"])
    weather = pd.read_csv(paths.interim / "weather_hourly_clean.csv.gz", parse_dates=["hour_utc"])
    return hourly, weather


def coverage_table(daily: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for city, x in daily.groupby("city"):
        rows.append(dict(city=city, first_date=x["date"].min().date(), last_date=x["date"].max().date(),
                         days=len(x), days_with_pm25=int(x["pm25_mean"].notna().sum()),
                         coverage=round(float(x["pm25_mean"].notna().mean()), 3),
                         median_stations_per_day=float(x["n_stations"].median())))
    return pd.DataFrame(rows)


def export_dashboard(paths, daily, city_hourly, station_sum, model_res) -> dict:
    """Tidy CSVs for Power BI / Tableau. One fact per row, no merged cells, ISO dates."""
    d = daily.copy()
    d["month_name"] = d["date"].dt.strftime("%b")
    d["aqi_category"] = pd.cut(d["pm25_mean"], EPA_BREAKS, labels=EPA_LABELS, right=False).astype(str)
    d.loc[d["pm25_mean"].isna(), "aqi_category"] = np.nan
    d["wind_class"] = pd.cut(d["wind_mean"], [0, 1.5, 3, 5, 100],
                             labels=["< 1.5 m/s", "1.5-3 m/s", "3-5 m/s", "> 5 m/s"], right=False).astype(str)
    d.loc[d["wind_mean"].isna(), "wind_class"] = np.nan
    keep = ["date", "city", "year", "month", "month_name", "season", "is_heating", "pm25_mean",
            "pm25_max_hour", "exceeds_who", "exceeds_usg", "aqi_category", "n_stations",
            "temp_mean", "temp_min", "temp_max", "rh_mean", "precip_sum", "pressure_mean",
            "wind_mean", "wind_dir_deg", "wind_class", "cloud_mean", "calm_clear_night_hours",
            "blh_mean", "t850_minus_t2m"]
    d[[c for c in keep if c in d.columns]].to_csv(paths.processed / "dashboard_daily.csv", index=False)

    prof = (city_hourly.assign(month=lambda x: x["date"].dt.month)
            .groupby(["city", "month", "hour_local"])["pm25"]
            .agg(pm25_median="median", pm25_mean="mean", n="size").round(2).reset_index())
    prof.to_csv(paths.processed / "dashboard_hourly_profile.csv", index=False)
    station_sum.to_csv(paths.processed / "dashboard_stations.csv", index=False)
    out = {"daily": len(d), "profile": len(prof), "stations": len(station_sum)}

    if model_res is not None:
        p = model_res["predictions"].copy()
        p["target_date"] = p["date"] + pd.Timedelta(days=1)
        long = p.melt(id_vars=["target_date", "city", "split", "y_next"], value_vars=M.MODEL_ORDER,
                      var_name="model", value_name="prediction")
        long = long.rename(columns={"y_next": "actual"})
        long["model_label"] = long["model"].map(P.MODEL_LABELS)
        long.to_csv(paths.processed / "dashboard_forecast.csv", index=False)
        model_res["scores"].to_csv(paths.processed / "dashboard_forecast_scores.csv", index=False)
        out["forecast"] = len(long)
    return out


def _fmt(x, nd=1):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{nd}f}"


def write_summary(paths, ctx: dict, synthetic: bool) -> str:
    """Plain-language list of the key numbers of THIS run (for the report and slides)."""
    t = ctx["tables"]
    L = []
    if synthetic:
        L += ["> **SYNTHETIC DATA - dry run of the pipeline. These numbers are invented and must not "
              "be used in the report.**", ""]
    L += ["# Results summary (auto-generated)", "",
          "Every number below is read from the tables in `reports/tables/` produced by the last run.", ""]
    cov = t["coverage"]
    L += ["## Data coverage", ""]
    for r in cov.itertuples():
        L.append(f"- **{r.city}**: {r.first_date} to {r.last_date}; PM2.5 available on "
                 f"{r.days_with_pm25:,} of {r.days:,} days ({r.coverage:.0%}); median "
                 f"{r.median_stations_per_day:.0f} station(s) per day.")
    L += ["", "## Seasonality", ""]
    d = t["descriptive"]
    for city, g in d.groupby("city"):
        h = g[g["season"].str.startswith("Heating")].iloc[0]
        n = g[g["season"].str.startswith("Non")].iloc[0]
        L.append(f"- **{city}**: median daily PM2.5 = {h['median']:.1f} ug/m3 in the heating season vs "
                 f"{n['median']:.1f} outside it; {h['share_over_who_15']:.0%} vs {n['share_over_who_15']:.0%} "
                 f"of days exceed the WHO 24-h guideline ({C.WHO_24H:.0f}); "
                 f"{h['share_over_usg_35_5']:.0%} vs {n['share_over_usg_35_5']:.0%} exceed {C.USG_THRESHOLD}.")
    hv = t.get("heating_vs_non")
    if hv is not None and len(hv):
        L += ["", "## Heating season vs the rest (Mann-Whitney, effect size, block-bootstrap CI)", ""]
        for r in hv.itertuples():
            L.append(f"- **{r.city}**: ratio of medians {r.ratio_of_medians:.1f}x; Cliff's delta "
                     f"{r.cliffs_delta:.2f}; median difference {r.median_diff_ci95_low:.1f} to "
                     f"{r.median_diff_ci95_high:.1f} ug/m3 (95 % block-bootstrap CI). The naive p-value "
                     "is not quoted because days are autocorrelated.")
    reg = t.get("regression")
    if reg is not None and len(reg):
        L += ["", "## Regression: log(PM2.5) ~ weather + heating flag (HAC standard errors)", ""]
        for city, g in reg.groupby("city"):
            def eff(term):
                r = g[g["term"] == term]
                return None if r.empty else r.iloc[0]
            parts = []
            for term, label in (("heating_season", "heating season"), ("wind_mean", "+1 SD wind speed"),
                                ("temp_mean", "+1 SD temperature"), ("rainy_day", "rainy day")):
                r = eff(term)
                if r is not None:
                    parts.append(f"{label}: {r['pct_effect']:+.0f} % (p={r['p']:.3f})")
            L.append(f"- **{city}**: " + "; ".join(parts))
        dg = t["regression_diagnostics"]
        L.append("")
        for r in dg.itertuples():
            L.append(f"  - {r.city}: R2 = {r.r2:.2f}, Durbin-Watson = {r.durbin_watson:.2f} "
                     "(values far below 2 = autocorrelated residuals, hence HAC errors), "
                     f"max VIF = {r.max_vif:.1f} ({r.max_vif_term}).")
    sc = ctx.get("scores")
    if sc is not None:
        L += ["", "## Forecasting tomorrow's PM2.5 (test period, all cities)", ""]
        a = sc[sc["scope"] == "all cities"].set_index("model")
        for k in M.MODEL_ORDER:
            r = a.loc[k]
            L.append(f"- {P.MODEL_LABELS[k]}: MAE {r['mae']:.1f}, RMSE {r['rmse']:.1f}, R2 {r['r2']:.2f}; "
                     f"MAE skill vs persistence {r['mae_skill_vs_persistence']:+.0%}.")
        imp = ctx["importance"].head(5)
        L += ["", "Top features of the boosted model (permutation importance): "
              + ", ".join(P._label(f) for f in imp["feature"]) + ".",
              "", "Caveat: tomorrow's weather comes from reanalysis, not from a forecast, so the "
              "weather models are an optimistic upper bound."]
    text = "\n".join(L) + "\n"
    (paths.reports / "results_summary.md").write_text(text, encoding="utf-8")
    return text


def run(data_dir=None, skip_clean=False, quick=False, n_boot=2000) -> dict:
    warnings.filterwarnings("ignore", category=FutureWarning)
    paths = C.get_paths(data_dir)
    synthetic = (paths.data / "SYNTHETIC_DATA_README.txt").exists()
    P.WATERMARK = "SYNTHETIC DATA - dry run, not real" if synthetic else None

    if skip_clean and (paths.interim / "openaq_hourly_clean.csv.gz").exists():
        hourly, weather = _load_clean(paths)
        station_sum = pd.read_csv(paths.interim / "station_summary.csv")
    else:
        res = K.run(data_dir)
        hourly, weather, station_sum = res["hourly"], res["weather"], res["stations"]

    city_hourly = F.city_hourly_pm25(hourly)
    daily = F.build_daily_table(F.daily_pm25(city_hourly), F.daily_weather(weather))
    daily.to_csv(paths.processed / "daily_city_table.csv", index=False)

    # ---- statistics -----------------------------------------------------------
    tables = {
        "coverage": coverage_table(daily),
        "descriptive": S.describe_table(daily),
        "monthly_median_pm25": S.pivot_month_city(daily).reset_index(),
        "weekday_vs_weekend": S.describe_table(daily, by=("city", "is_weekend")),
        "heating_vs_non": S.heating_vs_non(daily, n_boot=300 if quick else n_boot),
        "city_paired": S.city_paired(daily),
        "exceedance_chi2": S.exceedance_chi2(daily),
        "spearman": S.spearman_table(daily, CORR_FEATURES),
    }
    wind_summary, wind_test = S.kruskal_by_wind(daily)
    tables["wind_class_summary"], tables["wind_kruskal"] = wind_summary, wind_test
    tables["regression"], tables["regression_diagnostics"] = S.regression_per_city(daily)
    tables["station_summary"] = station_sum

    # ---- forecasting ----------------------------------------------------------
    model_table = F.build_model_table(daily)
    model_table.to_csv(paths.processed / "model_table.csv", index=False)
    model_res, scores, importance = None, None, None
    try:
        model_res = M.run_forecast(model_table, n_perm=3 if quick else 10, quick=quick)
        scores, importance = model_res["scores"], model_res["importance"]
        tables["forecast_scores"] = scores
        tables["forecast_importance"] = importance
        tables["forecast_ridge_coefficients"] = model_res["ridge_coefficients"]
        tables["forecast_seasonal_mae"] = model_res["seasonal_mae"]
        tables["forecast_chosen_params"] = pd.DataFrame(
            [dict(model=k, params=str(v["params"]), valid_mae=v["valid_mae"])
             for k, v in model_res["chosen"].items()])
        sd = model_res["split_dates"]
        tables["forecast_split_dates"] = pd.DataFrame(
            [dict(split=k, first=v[0].date(), last=v[1].date()) for k, v in sd.items()])
    except ValueError as exc:  # too little data: keep everything else working
        print(f"Forecast skipped: {exc}")

    for name, df in tables.items():
        df.to_csv(paths.tables / f"{name}.csv", index=False)

    # ---- figures --------------------------------------------------------------
    f = paths.figures
    figs = [P.fig_seasonal_cycle(daily, f / "01_seasonal_cycle.png"),
            P.fig_timeseries(daily, f / "02_timeseries.png"),
            P.fig_hour_month_heatmap(city_hourly, f / "03_hour_month_heatmap.png"),
            P.fig_weather_relations(daily, f / "04_weather_relations.png"),
            P.fig_correlation(tables["spearman"], f / "05_correlation.png"),
            P.fig_wind_classes(daily, f / "06_wind_classes.png")]
    if model_res is not None:
        figs += [P.fig_forecast(model_res["predictions"], f / "07_forecast.png"),
                 P.fig_model_scores(scores, f / "08_model_scores.png"),
                 P.fig_importance(importance, f / "09_importance.png")]

    exports = export_dashboard(paths, daily, city_hourly, station_sum, model_res)
    ctx = dict(tables=tables, scores=scores, importance=importance)
    summary = write_summary(paths, ctx, synthetic)
    return dict(paths=paths, daily=daily, city_hourly=city_hourly, hourly=hourly, weather=weather,
                station_summary=station_sum, tables=tables, model_table=model_table,
                model=model_res, figures=figs, exports=exports, summary=summary, synthetic=synthetic)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--skip-clean", action="store_true", help="reuse data/interim from a previous run")
    ap.add_argument("--quick", action="store_true", help="smaller bootstrap/grid: for dry runs only")
    args = ap.parse_args(argv)
    res = run(args.data_dir, skip_clean=args.skip_clean, quick=args.quick)
    print(res["summary"])
    print(f"Figures: {len(res['figures'])} in {res['paths'].figures}")
    print(f"Tables:  {res['paths'].tables}\nDashboard data: {res['paths'].processed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
