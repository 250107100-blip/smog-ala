"""Static figures for the report and slides (matplotlib, no seaborn needed).

Design rules followed (from the data-viz method used for this project):
* colour follows the entity: Almaty is always blue, Astana always orange; models
  keep their own colours across charts; baselines are neutral grey;
* a legend whenever there are >= 2 series, plus direct labels where there is room;
* thin marks, recessive hairline grid, text in neutral ink (never in series colour);
* sequential magnitude = one blue ramp; polarity (correlation) = blue<->red with a
  grey midpoint;
* one y axis per panel, never a dual axis.
The orange / aqua series sit below 3:1 contrast on white, which is why every
series is also named by a legend or a direct label.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from . import config as C  # noqa: E402

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SEQ = LinearSegmentedColormap.from_list("seq_blue", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
DIV = LinearSegmentedColormap.from_list("div_bluered", ["#257de0", "#efefef", "#ec4647"])
MODEL_COLORS = {"persistence": "#8a8a8a", "climatology": "#bdbdbd", "ridge_history": "#00b894",
                "ridge_weather": "#00b894", "gbm_weather": "#6a4ce2"}
MODEL_LABELS = {"persistence": "Persistence (yesterday)", "climatology": "Monthly climatology",
                "ridge_history": "Ridge, history only", "ridge_weather": "Ridge + weather",
                "gbm_weather": "Gradient boosting + weather"}
FEATURE_LABELS = {
    "temp_mean": "Mean temperature", "wind_mean": "Mean wind speed", "pressure_mean": "Surface pressure",
    "cloud_mean": "Cloud cover", "precip_sum": "Precipitation", "calm_clear_night_hours": "Calm, clear night hours",
    "blh_mean": "Boundary-layer height", "t850_minus_t2m": "Temp. 850 hPa minus surface",
    "pm25_t": "PM2.5 today", "pm25_lag1": "PM2.5 yesterday", "pm25_lag2": "PM2.5 two days ago",
    "pm25_roll7": "PM2.5 7-day mean", "is_heating_next": "Heating season (tomorrow)",
    "month_sin": "Month (sin)", "month_cos": "Month (cos)", "is_weekend_next": "Weekend (tomorrow)",
    "city_Astana": "City = Astana", "next_pressure_change": "Pressure change (tomorrow)",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "axes.titlecolor": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "figure.dpi": 110, "savefig.dpi": 160, "legend.frameon": False,
})


def _label(feat: str) -> str:
    if feat.startswith("next_") and feat[5:] in FEATURE_LABELS:
        return FEATURE_LABELS[feat[5:]] + " (tomorrow)"
    if feat.startswith("wx_") and feat[3:] in FEATURE_LABELS:
        return FEATURE_LABELS[feat[3:]]
    return FEATURE_LABELS.get(feat, feat)


def _title(fig, title, subtitle=None, y=0.995):
    fig.text(0.01, y, title, fontsize=13, fontweight="bold", color=INK, va="top", ha="left")
    if subtitle:
        fig.text(0.01, y - 0.055, subtitle, fontsize=9, color=INK2, va="top", ha="left")


WATERMARK: str | None = None  # set by the pipeline for synthetic dry runs


def _save(fig, path: Path) -> Path:
    if WATERMARK:
        fig.text(0.995, 0.995, WATERMARK, color="#c0392b", fontsize=9, ha="right", va="top",
                 fontweight="bold")
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def _who_line(ax, x_text=None):
    ax.axhline(C.WHO_24H, color=INK2, lw=1, ls=(0, (4, 3)), zorder=1)
    if x_text is not None:
        ax.text(x_text, C.WHO_24H, " WHO 24-h guideline (15 µg/m³)", fontsize=8, color=INK2,
                va="bottom", ha="left")


def fig_seasonal_cycle(daily: pd.DataFrame, out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(7.4, 4.0))
    for city, g in daily.dropna(subset=["pm25_mean"]).groupby("city"):
        q = g.groupby("month")["pm25_mean"].quantile([.25, .5, .75]).unstack()
        col = C.CITY_COLORS[city]
        ax.fill_between(q.index, q[0.25], q[0.75], color=col, alpha=0.14, lw=0)
        ax.plot(q.index, q[0.5], color=col, lw=2, marker="o", ms=5, label=f"{city} (median, IQR band)")
        peak = q[0.5].idxmax()
        ax.text(peak, q.loc[peak, 0.5] + 4, city, color=INK, fontsize=9, ha="center", fontweight="bold")
    _who_line(ax, x_text=1.0)
    ax.set_xticks(range(1, 13), MONTHS)
    ax.set_ylabel("Daily mean PM2.5, µg/m³")
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper center", ncol=2)
    _title(fig, "Winter smog: PM2.5 climbs in the heating season",
           "Median daily PM2.5 by calendar month; band = middle 50 % of days")
    fig.subplots_adjust(top=0.82)
    return _save(fig, out)


def fig_timeseries(daily: pd.DataFrame, out: Path) -> Path:
    cities = list(daily["city"].unique())
    fig, axes = plt.subplots(len(cities), 1, figsize=(8.4, 2.9 * len(cities)), sharex=True)
    axes = np.atleast_1d(axes)
    for ax, city in zip(axes, cities):
        g = daily[daily["city"] == city].set_index("date")["pm25_mean"]
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        col = C.CITY_COLORS[city]
        ax.plot(g.index, g.values, color=col, lw=0.8, alpha=0.55, label="Daily mean")
        ax.plot(g.index, g.rolling(30, min_periods=20, center=True).median(), color=col, lw=2,
                label="30-day rolling median")
        _who_line(ax)
        ax.set_ylabel("PM2.5, µg/m³")
        ax.text(0.01, 0.92, city, transform=ax.transAxes, fontsize=10, fontweight="bold", va="top")
        ax.set_ylim(bottom=0)
        if ax is axes[0]:
            ax.legend(loc="upper right", ncol=2)
    axes[-1].set_xlabel("")
    _title(fig, "Daily PM2.5 over the whole study period",
           "Dashed line = WHO 2021 24-hour guideline, 15 µg/m³", y=1.0)
    fig.subplots_adjust(top=0.88, hspace=0.12)
    return _save(fig, out)


def fig_hour_month_heatmap(city_hourly: pd.DataFrame, out: Path) -> Path:
    cities = list(city_hourly["city"].unique())
    tabs = {c: city_hourly[city_hourly["city"] == c].assign(month=lambda d: d["date"].dt.month)
            .pivot_table(index="month", columns="hour_local", values="pm25", aggfunc="median")
            .reindex(index=range(1, 13), columns=range(24)) for c in cities}
    vmax = max(np.nanpercentile(t.values, 99) for t in tabs.values())
    fig, axes = plt.subplots(1, len(cities), figsize=(4.6 * len(cities), 4.4), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, c in zip(axes, cities):
        im = ax.imshow(tabs[c].values, aspect="auto", cmap=SEQ, vmin=0, vmax=vmax, origin="upper")
        ax.set_title(c, fontsize=10, fontweight="bold", loc="left")
        ax.set_xticks(range(0, 24, 3), [f"{h:02d}" for h in range(0, 24, 3)])
        ax.set_yticks(range(12), MONTHS)
        ax.grid(False)
        ax.set_xlabel("Local hour")
        for s in ax.spines.values():
            s.set_visible(False)
    fig.subplots_adjust(top=0.84, right=0.89, wspace=0.08)
    cax = fig.add_axes([0.91, 0.16, 0.017, 0.64])
    cb = fig.colorbar(im, cax=cax)
    cb.set_label("Median PM2.5, µg/m³", color=INK2)
    cb.outline.set_visible(False)
    _title(fig, "When in the day and year the air is worst",
           "Median PM2.5 by month and local hour; same colour scale in both cities", y=1.0)
    return _save(fig, out)


def fig_weather_relations(daily: pd.DataFrame, out: Path) -> Path:
    specs = [("temp_mean", "Mean daily temperature, °C"), ("wind_mean", "Mean daily wind speed, m/s")]
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 4.2))
    for ax, (feat, xlabel) in zip(axes, specs):
        for city, g in daily.dropna(subset=["pm25_mean", feat]).groupby("city"):
            col = C.CITY_COLORS[city]
            ax.scatter(g[feat], g["pm25_mean"], s=7, color=col, alpha=0.22, lw=0)
            bins = pd.qcut(g[feat], 12, duplicates="drop")
            med = g.groupby(bins, observed=True).agg(x=(feat, "median"), y=("pm25_mean", "median"))
            ax.plot(med["x"], med["y"], color=col, lw=2.2, label=f"{city} (binned median)")
            ax.text(med["x"].iloc[-1], med["y"].iloc[-1], f" {city}", fontsize=9, fontweight="bold",
                    ha="left", va="center")
        ax.set_yscale("log")
        ax.set_yticks([5, 10, 20, 50, 100, 200], ["5", "10", "20", "50", "100", "200"])
        ax.set_xlabel(xlabel)
    axes[0].set_ylabel("Daily mean PM2.5, µg/m³ (log scale)")
    axes[0].legend(loc="lower left")
    _title(fig, "Cold, still days are the smoggy days",
           "Each dot is one day. Lines = median PM2.5 in 12 equal-sized bins of the x variable. "
           "Association, not proof of cause.", y=1.0)
    fig.subplots_adjust(top=0.82, wspace=0.18)
    return _save(fig, out)


def fig_correlation(table: pd.DataFrame, out: Path) -> Path:
    """table: output of stats_tests.spearman_table."""
    feats = [f for f in table["feature"].unique()]
    cities = list(table["city"].unique())
    mat = table.pivot(index="feature", columns="city", values="rho").reindex(index=feats, columns=cities)
    ns = table.pivot(index="feature", columns="city", values="p_adjusted").reindex(index=feats, columns=cities) >= 0.05
    fig, ax = plt.subplots(figsize=(4.8 + 0.4 * len(cities), 0.46 * len(feats) + 1.7))
    im = ax.imshow(mat.values, cmap=DIV, vmin=-1, vmax=1, aspect="auto")
    ax.set_xticks(range(len(cities)), cities)
    ax.set_yticks(range(len(feats)), [_label(f) for f in feats])
    ax.xaxis.tick_top()
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    for i in range(len(feats)):
        for j in range(len(cities)):
            v = mat.values[i, j]
            if np.isnan(v):
                continue
            txt = f"{v:+.2f}" + (" ns" if ns.values[i, j] else "")
            ax.text(j, i, txt, ha="center", va="center", fontsize=9,
                    color="white" if abs(v) > 0.6 else INK)
    cb = fig.colorbar(im, ax=ax, shrink=0.8, pad=0.03)
    cb.set_label("Spearman rho", color=INK2)
    cb.outline.set_visible(False)
    _title(fig, "What moves with PM2.5", "Spearman correlation with daily PM2.5. "
           "'ns' = not significant after correcting for autocorrelation", y=1.0)
    fig.subplots_adjust(top=0.80)
    return _save(fig, out)


def fig_wind_classes(daily: pd.DataFrame, out: Path) -> Path:
    d = daily.dropna(subset=["pm25_mean", "wind_mean"])
    d = d[d["is_heating"]]
    bins = [0, 1.5, 3, 5, 100]
    labels = ["< 1.5", "1.5-3", "3-5", "> 5"]
    cities = list(d["city"].unique())
    fig, axes = plt.subplots(1, len(cities), figsize=(4.4 * len(cities), 4.0), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, city in zip(axes, cities):
        g = d[d["city"] == city].assign(w=lambda x: pd.cut(x["wind_mean"], bins, labels=labels, right=False))
        data = [g.loc[g["w"] == lab, "pm25_mean"].values for lab in labels]
        bp = ax.boxplot(data, tick_labels=[f"{l}\n(n={len(x)})" for l, x in zip(labels, data)],
                        patch_artist=True, widths=0.55, showfliers=False,
                        medianprops=dict(color=INK, lw=1.6), whiskerprops=dict(color=AXIS),
                        capprops=dict(color=AXIS), boxprops=dict(edgecolor=AXIS))
        for patch in bp["boxes"]:
            patch.set_facecolor(C.CITY_COLORS[city])
            patch.set_alpha(0.55)
        ax.set_title(city, loc="left", fontsize=10, fontweight="bold")
        ax.set_xlabel("Mean daily wind speed, m/s")
        ax.set_yscale("log")
        ax.set_yticks([5, 10, 20, 50, 100, 200], ["5", "10", "20", "50", "100", "200"])
    axes[0].set_ylabel("Daily mean PM2.5, µg/m³ (log scale)")
    _title(fig, "Wind clears the air, even within the heating season",
           "Heating-season days only (Oct-Apr), grouped by wind speed; line = median, box = middle 50 %", y=1.0)
    fig.subplots_adjust(top=0.80, wspace=0.08)
    return _save(fig, out)


def fig_forecast(preds: pd.DataFrame, out: Path, last_days=150) -> Path:
    te = preds[preds["split"] == "test"]
    cities = list(te["city"].unique())
    fig, axes = plt.subplots(len(cities), 1, figsize=(8.6, 3.1 * len(cities)), sharex=False)
    axes = np.atleast_1d(axes)
    lines = [("y_next", "Actual", INK, "-", 1.6), ("persistence", MODEL_LABELS["persistence"], MODEL_COLORS["persistence"], (0, (4, 2)), 1.4),
             ("ridge_weather", MODEL_LABELS["ridge_weather"], MODEL_COLORS["ridge_weather"], "-", 1.8),
             ("gbm_weather", MODEL_LABELS["gbm_weather"], MODEL_COLORS["gbm_weather"], "-", 1.8)]
    for ax, city in zip(axes, cities):
        g = te[te["city"] == city].sort_values("date")
        g = g[g["date"] >= g["date"].max() - pd.Timedelta(days=last_days)]
        # the target is tomorrow's value, so plot against the target date
        x = g["date"] + pd.Timedelta(days=1)
        for col, lab, c, ls, lw in lines:
            ax.plot(x, g[col], color=c, ls=ls, lw=lw, label=lab)
        ax.set_ylabel("PM2.5, µg/m³")
        ax.text(0.01, 0.93, city, transform=ax.transAxes, fontsize=10, fontweight="bold", va="top")
        ax.set_ylim(bottom=0)
        if ax is axes[0]:
            ax.legend(loc="upper right", ncol=2, fontsize=8)
    _title(fig, "Tomorrow's PM2.5: forecast vs what happened",
           f"Held-out test period, last {last_days} days shown. Weather inputs are reanalysis, "
           "so this is an optimistic upper bound", y=1.0)
    fig.subplots_adjust(top=0.88, hspace=0.25)
    return _save(fig, out)


def fig_model_scores(scores: pd.DataFrame, out: Path) -> Path:
    s = scores[scores["split"] == "test"]
    scopes = list(s["scope"].unique())
    order = ["persistence", "climatology", "ridge_history", "ridge_weather", "gbm_weather"]
    fig, axes = plt.subplots(1, len(scopes), figsize=(3.9 * len(scopes), 3.4), sharex=True)
    axes = np.atleast_1d(axes)
    for ax, scope in zip(axes, scopes):
        g = s[s["scope"] == scope].set_index("model").loc[order]
        y = np.arange(len(order))[::-1]
        bars = ax.barh(y, g["mae"], color=[MODEL_COLORS[m] for m in order], height=0.62)
        for b, m in zip(bars, order):
            if m == "ridge_history":
                b.set_hatch("///")
                b.set_edgecolor("white")
        for yi, v in zip(y, g["mae"]):
            ax.text(v + 0.2, yi, f"{v:.1f}", va="center", fontsize=8.5, color=INK)
        ax.set_yticks(y, [MODEL_LABELS[m] for m in order] if ax is axes[0] else [])
        ax.set_title(scope[0].upper() + scope[1:], loc="left", fontsize=10, fontweight="bold")
        ax.set_xlabel("MAE, µg/m³ (lower is better)")
        ax.grid(axis="y", visible=False)
    _title(fig, "Does weather help predict tomorrow's smog?",
           "Mean absolute error on the untouched test period. Hatched = no weather input", y=1.0)
    fig.subplots_adjust(top=0.80, wspace=0.12)
    return _save(fig, out)


def fig_importance(importance: pd.DataFrame, out: Path, top=10) -> Path:
    d = importance.head(top).iloc[::-1]
    fig, ax = plt.subplots(figsize=(7.0, 0.42 * len(d) + 1.6))
    ax.barh([_label(f) for f in d["feature"]], d["importance"], xerr=d["sd"], color=MODEL_COLORS["gbm_weather"],
            height=0.62, error_kw=dict(ecolor=INK2, lw=1, capsize=2))
    ax.set_xlabel("Increase in error when the feature is shuffled (log-MAE)")
    ax.grid(axis="y", visible=False)
    _title(fig, "What the boosted model relies on",
           "Permutation importance on the test period; whiskers = ±1 SD over repeats", y=1.0)
    fig.subplots_adjust(top=0.84, left=0.32)
    return _save(fig, out)
