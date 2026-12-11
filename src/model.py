"""Step 5 (advanced part) - forecast tomorrow's PM2.5 and ask what the weather adds.

Question: how much better than naive guesses can we predict the city's PM2.5 for
day t+1, and which weather signals carry the information?

Models, from naive to rich (everything evaluated on the SAME rows):
  persistence       y(t+1) = y(t)                                  baseline 1
  climatology       mean of the same city and calendar month       baseline 2
  ridge_history     ridge regression on PM2.5 history + calendar   improvement 1 (no weather)
  ridge_weather     + weather of day t+1                           improvement 2
  gbm_weather       gradient boosting, same inputs as ridge_weather improvement 3

Validity rules followed:
* split by TIME, never at random (train -> validation -> test, in that order);
* all preprocessing is fitted on the training rows only;
* hyper-parameters are chosen on validation, the final model is refitted on
  train+validation and scored once on the untouched test period;
* ``next_*`` weather comes from reanalysis, not a forecast, so weather skill is an
  optimistic upper bound (stated in the report).
"""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import average_precision_score, f1_score, mean_absolute_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import config as C
from .features import model_feature_sets

MODEL_ORDER = ["persistence", "climatology", "ridge_history", "ridge_weather", "gbm_weather"]


def time_split(table: pd.DataFrame, test_days=365, valid_days=365) -> pd.DataFrame:
    """Chronological split. With < 3 years of data fall back to 70/15/15 by date."""
    dates = table["date"]
    span = (dates.max() - dates.min()).days
    if span >= 3 * 365:
        test_start = dates.max() - pd.Timedelta(days=test_days - 1)
        valid_start = test_start - pd.Timedelta(days=valid_days)
    else:
        uniq = np.sort(dates.unique())
        valid_start = pd.Timestamp(uniq[int(len(uniq) * 0.70)])
        test_start = pd.Timestamp(uniq[int(len(uniq) * 0.85)])
    out = table.copy()
    out["split"] = np.where(dates >= test_start, "test",
                            np.where(dates >= valid_start, "valid", "train"))
    return out


def metrics(y_true, y_pred, threshold=C.USG_THRESHOLD) -> dict:
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    out = dict(n=len(y_true), mae=mean_absolute_error(y_true, y_pred),
               rmse=float(np.sqrt(np.mean((y_true - y_pred) ** 2))),
               r2=r2_score(y_true, y_pred), bias=float(np.mean(y_pred - y_true)))
    bad = y_true >= threshold
    if 0 < bad.sum() < len(bad):
        out["pr_auc_bad_day"] = average_precision_score(bad, y_pred)
        out["f1_bad_day"] = f1_score(bad, y_pred >= threshold)
        out["bad_day_share"] = bad.mean()
    return out


def _ridge(alpha):
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=alpha))


def _gbm(depth, lr, iters, l2):
    return HistGradientBoostingRegressor(max_depth=depth, learning_rate=lr, max_iter=iters,
                                         l2_regularization=l2, random_state=C.RANDOM_SEED)


def _fit_select(builder, grid, X_tr, y_tr, X_va, y_va):
    """Pick the hyper-parameters with the lowest validation MAE (on the original scale)."""
    best, best_mae = None, np.inf
    for params in grid:
        m = builder(*params).fit(X_tr, np.log1p(y_tr))
        mae = mean_absolute_error(y_va, np.expm1(m.predict(X_va)))
        if mae < best_mae:
            best, best_mae = params, mae
    return best, best_mae


def run_forecast(table: pd.DataFrame, n_perm=10, quick=False) -> dict:
    fs = model_feature_sets(table)
    t = table.dropna(subset=["y_next", "pm25_t"]).copy()
    t = time_split(t)
    tr, va, te = (t[t["split"] == s] for s in ("train", "valid", "test"))
    trva = pd.concat([tr, va])
    if min(len(tr), len(va), len(te)) < 30:
        raise ValueError("Not enough data in one of the splits for a forecast")

    pred = {"persistence": t["pm25_t"].values}
    clim = tr.groupby(["city", tr["date"].dt.month])["y_next"].mean()
    # climatology for target month = month of day t+1
    next_month = (t["date"] + pd.Timedelta(days=1)).dt.month
    pred["climatology"] = [clim.get((c, m), np.nan) for c, m in zip(t["city"], next_month)]

    chosen = {}
    ridge_grid = [(a,) for a in (0.1, 1, 10, 100)]
    gbm_grid = [(3, 0.05, 200, 0.0)] if quick else list(itertools.product(
        (3, 5), (0.05, 0.1), (200, 400), (0.0, 1.0)))

    def fit_predict(name, builder, grid, cols):
        best, vmae = _fit_select(builder, grid, tr[cols], tr["y_next"], va[cols], va["y_next"])
        final = builder(*best).fit(trva[cols], np.log1p(trva["y_next"]))
        chosen[name] = dict(params=best, valid_mae=vmae)
        # predictions for all rows: models never saw test rows when fitted... except valid rows,
        # which are in-sample for the final model; only TEST rows are reported as skill.
        pred[name] = np.expm1(final.predict(t[cols]))
        return final

    fit_predict("ridge_history", _ridge, ridge_grid, fs["history"])
    final_ridge = fit_predict("ridge_weather", _ridge, ridge_grid, fs["history+weather"])
    final_gbm = fit_predict("gbm_weather", _gbm, gbm_grid, fs["history+weather"])

    preds = t[["date", "city", "split", "pm25_t", "y_next"]].copy()
    for k in MODEL_ORDER:
        preds[k] = np.clip(np.asarray(pred[k], float), 0, None)
    preds = preds.dropna(subset=MODEL_ORDER).reset_index(drop=True)

    # Skill is reported on the TEST period only. The final models were refitted on
    # train+validation, so scoring them on validation rows would be in-sample.
    rows = []
    test_preds = preds[preds["split"] == "test"]
    for scope, g in [("all cities", test_preds)] + [
            (c, test_preds[test_preds["city"] == c]) for c in test_preds["city"].unique()]:
        base = mean_absolute_error(g["y_next"], g["persistence"])
        for k in MODEL_ORDER:
            m = metrics(g["y_next"], g[k])
            rows.append(dict(split="test", scope=scope, model=k, **m,
                             mae_skill_vs_persistence=1 - m["mae"] / base))
    scores = pd.DataFrame(rows)

    # permutation importance of the GBM on the TEST rows (log scale, MAE)
    cols = fs["history+weather"]
    te_rows = te.dropna(subset=cols[:1])
    pi = permutation_importance(final_gbm, te_rows[cols], np.log1p(te_rows["y_next"]),
                                scoring="neg_mean_absolute_error", n_repeats=n_perm,
                                random_state=C.RANDOM_SEED)
    importance = (pd.DataFrame(dict(feature=cols, importance=pi.importances_mean,
                                    sd=pi.importances_std))
                  .sort_values("importance", ascending=False).reset_index(drop=True))

    coefs = None
    ridge = final_ridge[-1]
    coefs = (pd.DataFrame(dict(feature=cols, standardised_coef=ridge.coef_))
             .assign(abs_coef=lambda d: d["standardised_coef"].abs())
             .sort_values("abs_coef", ascending=False).drop(columns="abs_coef").reset_index(drop=True))

    # skill by season on the test set (does the model fail in a particular season?)
    te_p = preds[preds["split"] == "test"].copy()
    te_p["season"] = np.where((te_p["date"] + pd.Timedelta(days=1)).dt.month.isin(C.HEATING_MONTHS),
                              "Heating", "Non-heating")
    seasonal = (te_p.groupby("season")
                .apply(lambda g: pd.Series({k: mean_absolute_error(g["y_next"], g[k]) for k in MODEL_ORDER}),
                       include_groups=False).round(2).reset_index())
    return dict(predictions=preds, scores=scores.round(4), importance=importance,
                ridge_coefficients=coefs, chosen=chosen, seasonal_mae=seasonal,
                split_dates={s: (g["date"].min(), g["date"].max()) for s, g in t.groupby("split")})
