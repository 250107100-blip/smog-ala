"""Step 4 - statistics: descriptive tables, hypothesis tests, regression.

Everything here has a comment on what it assumes and what it does NOT show.
The key honesty point: daily pollution is strongly autocorrelated (a smoggy day
is usually followed by another), so a textbook p-value that treats 1 000 days as
1 000 independent observations is far too optimistic. We therefore report
(a) effect sizes, (b) block-bootstrap confidence intervals, (c) correlation
p-values with an effective sample size, and (d) regression with HAC
(Newey-West) standard errors.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from . import config as C


# ------------------------------------------------------------------ descriptive
def describe_table(daily: pd.DataFrame, by=("city", "season"), col="pm25_mean") -> pd.DataFrame:
    g = daily.dropna(subset=[col]).groupby(list(by))[col]
    out = g.agg(n="size", mean="mean", sd="std", min="min",
                p25=lambda s: s.quantile(.25), median="median",
                p75=lambda s: s.quantile(.75), p95=lambda s: s.quantile(.95), max="max")
    out["share_over_who_15"] = daily.dropna(subset=[col]).groupby(list(by))["exceeds_who"].mean()
    out["share_over_usg_35_5"] = daily.dropna(subset=[col]).groupby(list(by))["exceeds_usg"].mean()
    return out.round(3).reset_index()


def pivot_month_city(daily: pd.DataFrame, col="pm25_mean", agg="median") -> pd.DataFrame:
    return daily.pivot_table(index="month", columns="city", values=col, aggfunc=agg).round(1)


# ------------------------------------------------------------- group comparison
def cliffs_delta(a, b) -> float:
    """Cliff's delta in [-1, 1] from the Mann-Whitney U statistic (rank-biserial)."""
    u = stats.mannwhitneyu(a, b, alternative="two-sided").statistic
    return 2 * u / (len(a) * len(b)) - 1


def block_bootstrap_median_diff(values, labels, block=14, n_boot=2000, seed=C.RANDOM_SEED):
    """CI for median(values | labels) - median(values | ~labels), resampling *blocks of days*.

    Resampling whole blocks keeps the day-to-day dependence inside each block, so the
    interval is honest about the fact that neighbouring days are not independent.
    """
    rng = np.random.default_rng(seed)
    v = np.asarray(values, float)
    g = np.asarray(labels, bool)
    n = len(v)
    block = max(1, min(block, n))
    n_blocks = int(np.ceil(n / block))
    diffs = []
    for _ in range(n_boot):
        starts = rng.integers(0, n - block + 1, n_blocks)
        idx = (starts[:, None] + np.arange(block)).ravel()[:n]
        vv, gg = v[idx], g[idx]
        if gg.all() or (~gg).all():
            continue
        diffs.append(np.median(vv[gg]) - np.median(vv[~gg]))
    return np.percentile(diffs, [2.5, 97.5])


def heating_vs_non(daily: pd.DataFrame, col="pm25_mean", n_boot=2000) -> pd.DataFrame:
    rows = []
    for city, g in daily.dropna(subset=[col]).groupby("city"):
        g = g.sort_values("date")
        a = g.loc[g["is_heating"], col].values
        b = g.loc[~g["is_heating"], col].values
        if len(a) < 10 or len(b) < 10:
            continue
        res = stats.mannwhitneyu(a, b, alternative="two-sided")
        lo, hi = block_bootstrap_median_diff(g[col].values, g["is_heating"].values, n_boot=n_boot)
        rows.append(dict(city=city, n_heating=len(a), n_non_heating=len(b),
                         median_heating=np.median(a), median_non_heating=np.median(b),
                         ratio_of_medians=np.median(a) / np.median(b),
                         mann_whitney_U=res.statistic, p_naive=res.pvalue,
                         cliffs_delta=cliffs_delta(a, b),
                         median_diff_ci95_low=lo, median_diff_ci95_high=hi))
    return pd.DataFrame(rows).round(4)


def city_paired(daily: pd.DataFrame, col="pm25_mean") -> pd.DataFrame:
    wide = daily.pivot(index="date", columns="city", values=col).dropna()
    cities = list(wide.columns)
    if len(cities) < 2:
        return pd.DataFrame()
    a, b = wide[cities[0]], wide[cities[1]]
    w = stats.wilcoxon(a, b)
    rho = stats.spearmanr(a, b)
    return pd.DataFrame([dict(city_a=cities[0], city_b=cities[1], paired_days=len(wide),
                              median_a=a.median(), median_b=b.median(),
                              median_of_differences=(a - b).median(),
                              wilcoxon_stat=w.statistic, p_naive=w.pvalue,
                              spearman_between_cities=rho.statistic)]).round(4)


def exceedance_chi2(daily: pd.DataFrame, threshold=C.USG_THRESHOLD, col="pm25_mean") -> pd.DataFrame:
    """Chi-square test: is the share of 'bad' days different in heating vs non-heating season?"""
    rows = []
    for city, g in daily.dropna(subset=[col]).groupby("city"):
        table = pd.crosstab(g["is_heating"], g[col] >= threshold)
        if table.shape != (2, 2):  # no exceedances in one season -> test undefined
            rows.append(dict(city=city, threshold=threshold, note="one cell empty; test not defined"))
            continue
        chi2, p, dof, _ = stats.chi2_contingency(table)
        n = table.values.sum()
        rows.append(dict(city=city, threshold=threshold,
                         share_bad_heating=table.loc[True, True] / table.loc[True].sum(),
                         share_bad_non_heating=table.loc[False, True] / table.loc[False].sum(),
                         chi2=chi2, dof=dof, p_naive=p, cramers_v=np.sqrt(chi2 / n)))
    return pd.DataFrame(rows).round(4)


def kruskal_by_wind(daily: pd.DataFrame, heating_only=True, col="pm25_mean",
                    bins=(0, 1.5, 3, 5, 100)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Does PM2.5 differ across wind-speed classes? (heating season only: removes the season confound)"""
    d = daily.dropna(subset=[col, "wind_mean"])
    if heating_only:
        d = d[d["is_heating"]]
    d = d.assign(wind_class=pd.cut(d["wind_mean"], bins=list(bins), right=False))
    summary = (d.groupby(["city", "wind_class"], observed=True)[col]
                 .agg(n="size", median="median", p25=lambda s: s.quantile(.25),
                      p75=lambda s: s.quantile(.75)).round(2).reset_index())
    rows = []
    for city, g in d.groupby("city"):
        groups = [x[col].values for _, x in g.groupby("wind_class", observed=True) if len(x) >= 5]
        if len(groups) < 2:
            continue
        h, p = stats.kruskal(*groups)
        n, k = len(g), len(groups)
        rows.append(dict(city=city, kruskal_H=h, p_naive=p,
                         epsilon_squared=(h - k + 1) / (n - k)))
    return summary, pd.DataFrame(rows).round(4)


# ------------------------------------------------------------------ correlation
def spearman_neff(x: pd.Series, y: pd.Series) -> dict:
    """Spearman rho with a p-value based on an effective sample size.

    n_eff = n * (1 - r1x*r1y) / (1 + r1x*r1y), r1 = lag-1 autocorrelation of each series
    (Bretherton et al. 1999). Strong autocorrelation -> smaller n_eff -> larger p-value.
    """
    ok = x.notna() & y.notna()
    xs, ys = x[ok], y[ok]
    n = len(xs)
    if n < 10:
        return dict(n=n, rho=np.nan, p_naive=np.nan, n_eff=np.nan, p_adjusted=np.nan)
    rho, p = stats.spearmanr(xs, ys)
    r1x, r1y = x.autocorr(1), y.autocorr(1)
    r1x = 0.0 if np.isnan(r1x) else r1x
    r1y = 0.0 if np.isnan(r1y) else r1y
    n_eff = float(np.clip(n * (1 - r1x * r1y) / (1 + r1x * r1y), 3, n))
    t = rho * np.sqrt((n_eff - 2) / max(1e-12, 1 - rho ** 2))
    p_adj = 2 * stats.t.sf(abs(t), n_eff - 2)
    return dict(n=n, rho=rho, p_naive=p, n_eff=n_eff, p_adjusted=p_adj)


def spearman_table(daily: pd.DataFrame, features, target="pm25_mean", subset=None) -> pd.DataFrame:
    rows = []
    for city, g in daily.groupby("city"):
        g = g.set_index("date").sort_index()
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        if subset is not None:
            g = g[subset(g)]
        for f in features:
            if f in g.columns:
                rows.append(dict(city=city, feature=f, **spearman_neff(g[target], g[f])))
    return pd.DataFrame(rows).round(4)


# ------------------------------------------------------------------- regression
def ols_hac(X: pd.DataFrame, y: pd.Series, maxlags: int = 7) -> dict:
    """OLS with Newey-West (HAC) standard errors, implemented with numpy only."""
    Xm = np.column_stack([np.ones(len(X)), X.values.astype(float)])
    names = ["const"] + list(X.columns)
    yv = y.values.astype(float)
    beta, *_ = np.linalg.lstsq(Xm, yv, rcond=None)
    resid = yv - Xm @ beta
    n, k = Xm.shape
    xtx_inv = np.linalg.inv(Xm.T @ Xm)
    xe = Xm * resid[:, None]
    s = xe.T @ xe
    for lag in range(1, maxlags + 1):
        w = 1 - lag / (maxlags + 1)
        gam = xe[lag:].T @ xe[:-lag]
        s += w * (gam + gam.T)
    cov = xtx_inv @ s @ xtx_inv * n / (n - k)
    se = np.sqrt(np.diag(cov))
    t = beta / se
    p = 2 * stats.t.sf(np.abs(t), n - k)
    tcrit = stats.t.ppf(0.975, n - k)
    ss_tot = ((yv - yv.mean()) ** 2).sum()
    r2 = 1 - (resid @ resid) / ss_tot
    table = pd.DataFrame(dict(term=names, coef=beta, se_hac=se, t=t, p=p,
                              ci95_low=beta - tcrit * se, ci95_high=beta + tcrit * se))
    dw = np.sum(np.diff(resid) ** 2) / np.sum(resid ** 2)
    return dict(table=table, r2=r2, n=n, durbin_watson=dw, resid=resid)


def vif(X: pd.DataFrame) -> pd.Series:
    """Variance inflation factors: > 5-10 means a predictor is nearly a mix of the others."""
    out = {}
    for c in X.columns:
        others = X.drop(columns=c)
        A = np.column_stack([np.ones(len(others)), others.values])
        b, *_ = np.linalg.lstsq(A, X[c].values, rcond=None)
        res = X[c].values - A @ b
        r2 = 1 - (res @ res) / ((X[c] - X[c].mean()) ** 2).sum()
        out[c] = 1 / max(1e-9, 1 - r2)
    return pd.Series(out)


def regression_per_city(daily: pd.DataFrame, maxlags: int = 7):
    """log(PM2.5) ~ weather + heating flag, per city. Returns (table, diagnostics).

    Numeric predictors are standardised, so each coefficient is the effect of a
    one-standard-deviation change; ``pct_effect`` = 100*(exp(coef)-1) is the
    resulting % change in PM2.5 holding the others fixed. Binary predictors
    (heating season, rainy day) are effects of switching the flag on.
    """
    rows, diag = [], []
    for city, g in daily.groupby("city"):
        d = g.sort_values("date").copy()
        d["rainy_day"] = (d["precip_sum"] > 1.0).astype(float)
        d["heating_season"] = d["is_heating"].astype(float)
        numeric = ["temp_mean", "wind_mean", "pressure_mean", "cloud_mean", "calm_clear_night_hours"]
        cols = numeric + ["rainy_day", "heating_season"]
        d = d.dropna(subset=["log_pm25"] + cols)
        if len(d) < 60:
            continue
        X = d[cols].copy()
        for c in numeric:
            X[c] = (X[c] - X[c].mean()) / X[c].std()
        res = ols_hac(X, d["log_pm25"], maxlags=maxlags)
        t = res["table"].copy()
        t["pct_effect"] = 100 * (np.exp(t["coef"]) - 1)
        t.loc[t["term"] == "const", "pct_effect"] = np.nan  # the intercept has no % interpretation
        t.insert(0, "city", city)
        rows.append(t)
        v = vif(X)
        diag.append(dict(city=city, n=res["n"], r2=res["r2"], durbin_watson=res["durbin_watson"],
                         max_vif=float(v.max()), max_vif_term=v.idxmax()))
    table = pd.concat(rows, ignore_index=True).round(4) if rows else pd.DataFrame()
    return table, pd.DataFrame(diag).round(4)
