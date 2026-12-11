# Smog in Almaty and Astana: what the weather explains, and what it does not

CSS 330 Final Project - *From Raw Data to Data Story*

> **Story in one sentence.** Almaty and Astana both suffer from winter PM2.5 smog; we measure how much worse
> the heating season is, which weather conditions make it worse, and whether tomorrow's smog can be predicted well
> enough to warn people - for the **environmental departments of the two city administrations and for residents**.

**Team:** _names and who did what (each member must be able to explain their own part)_

| Member | Part |
|---|---|
| _A_ | data collection, wrangling (`src/discover_openaq.py` ... `src/clean.py`, notebook 01) |
| _B_ | analysis and statistics (`src/stats_tests.py`, notebook 02) and the report |
| _C_ | forecast model (`src/model.py`, notebook 03), dashboard and slides |

## Why this topic

_Write this yourselves (2-3 sentences). The assignment asks you to explain why you chose the data. Our reason:
air pollution is a real, current local problem that is easy to understand, and the data are open._

## Questions

1. How much higher is PM2.5 in the heating season (Oct-Apr) than outside it, in each city?
2. Which weather conditions (cold, still air, low boundary layer, no rain) go with high PM2.5?
3. How often do days exceed the WHO guideline (15 ug/m3, 24 h) and the 35.5 ug/m3 level?
4. **Advanced part:** can tomorrow's city-wide PM2.5 be forecast better than "tomorrow = today", and does weather add skill?

## Data sources (cite these in the report)

| Source | What | Access | Licence / terms |
|---|---|---|---|
| [OpenAQ](https://openaq.org) archive (AWS open data) and API v3 | hourly PM2.5 (and PM10) from air-quality stations in both cities | public S3 archive, free API key for station discovery | **varies by data provider**; each station's licence is stored in `data/interim/stations.csv` (column `licenses`) and shown on its explore.openaq.org page. Cite the provider of every station you use |
| [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) (ERA5 reanalysis) | hourly temperature, wind, pressure, cloud, precipitation, boundary-layer height (if available) | no key, non-commercial use, < 10 000 calls/day | CC BY 4.0, credit "Weather data by Open-Meteo.com" |

No personal data are collected: only station-level measurements and gridded weather.
No website is scraped.

## Two *raw* sources, combined

PM2.5 (point sensors, irregular, many defects) is joined with weather (gridded, regular) on city and **local day**.
Wrangling decisions are documented automatically in [`reports/cleaning_log.md`](reports/cleaning_log.md)
(regenerated on every run from the real data): duplicates, patched values, `-999` sentinels, negative and
impossible values, stuck sensors, isolated spikes, sub-hourly vs hourly sensors, mixed UTC offsets and the
2024-03-01 time-zone change, short gaps, wind direction as a circular variable.

## How to run (real data)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export OPENAQ_API_KEY="..."          # free key from https://explore.openaq.org ; Windows PowerShell: $env:OPENAQ_API_KEY="..."
python -m src.discover_openaq        # finds stations -> data/interim/stations.csv
#   open stations.csv, check the stations, edit the 'selected' column if you disagree
python -m src.fetch_openaq           # raw daily files -> data/raw/openaq/   (resumable)
python -m src.fetch_weather          # raw weather JSON -> data/raw/weather/
python -m src.run_pipeline           # clean -> features -> statistics -> forecast -> figures -> dashboard data
```

Outputs: `reports/figures/*.png`, `reports/tables/*.csv`, `reports/cleaning_log.md`,
`reports/results_summary.md` (every key number of the run), and `data/processed/dashboard_*.csv`.

Then open the notebooks in `notebooks/` (01 wrangling, 02 analysis, 03 forecast) and read them top to bottom.
They run from the project root or from `notebooks/`.

If the OpenAQ API is blocked on your network, write `data/interim/stations.csv` by hand (columns:
`city,location_id,name,provider,selected`) using the location ids from explore.openaq.org, or use the AWS CLI:
`aws s3 sync --no-sign-request s3://openaq-data-archive/records/csv.gz/locationid=<ID>/ data/raw/openaq/locationid=<ID>/`.

## Dry run without internet (synthetic data)

To check that everything works before you have the real data:

```bash
python -m src.synth --data-dir data/synthetic
python -m src.run_pipeline --data-dir data/synthetic --quick
python -m pytest -q                  # unit tests + an end-to-end run on synthetic data
```

The synthetic data are invented, every figure made from them carries a red "SYNTHETIC DATA" mark, and
`results_summary.md` says so on top. **Never quote them in the report.**

## What is in the repository

```
src/
  discover_openaq.py  fetch_openaq.py  fetch_weather.py   step 1: raw data
  clean.py                                                step 2: wrangling + automatic cleaning log
  features.py                                             step 3: city-day table, lags, weather features
  stats_tests.py                                          step 4: tests, correlations, regression (HAC)
  model.py                                                step 5: forecast, baselines vs models
  plots.py  run_pipeline.py  synth.py                     figures, orchestration, offline test data
notebooks/    01_wrangling  02_analysis  03_forecast
dashboard/    DASHBOARD_SPEC.md  (build the Power BI / Tableau file from data/processed/)
docs/         REPORT_TEMPLATE.md  SLIDES_OUTLINE.md  DEFENCE_PREP.md
reports/      figures, tables, cleaning log, results summary (generated)
tests/        test_pipeline.py
```

## Methods in short

- **Wrangling:** string-first reading, UTC parsing with per-row offsets, unit/pollutant filter, duplicate and conflict
  resolution, impossible-value rules, hourly regularisation, stuck-sensor and spike rules (with a sensitivity
  check), station and day coverage thresholds (>= 18 valid hours per day).
- **City series:** median across stations per hour, then daily mean on **local** days (Asia/Almaty zone).
- **Statistics:** summary tables, pivots, Spearman correlations with an autocorrelation-adjusted p-value,
  Mann-Whitney + Cliff's delta + block-bootstrap CI (heating vs not), chi-square (share of bad days),
  Kruskal-Wallis (wind classes), Wilcoxon (city vs city), OLS on log(PM2.5) with Newey-West standard errors and VIF.
- **Forecast (advanced part):** persistence and monthly-climatology baselines, ridge without and with weather,
  gradient boosting with weather; chronological train/validation/test split, hyper-parameters chosen on validation,
  scored once on the test year; MAE/RMSE/R2/bias and "bad day" PR-AUC/F1; permutation importance.

## Limitations (say them out loud in the defence)

- Stations differ (reference monitors vs low-cost sensors); the city series is a robust summary, not "the truth".
- Timestamp conventions (start vs end of hour) differ between providers and are not corrected.
- ERA5 reanalysis is a gridded model product, not a station measurement. In the forecast, tomorrow's weather comes
  from reanalysis, not from a real forecast, so weather skill is an **optimistic upper bound**.
- Observational data: associations, not causal effects. Temperature mixes weather and heating demand.
- Daily values are autocorrelated; naive p-values are too optimistic, so effect sizes and bootstrap/HAC intervals are reported.
- WHO 2021 guideline: 15 ug/m3 (24 h). The 35.5 ug/m3 level and the AQI categories in the dashboard follow the US EPA
  PM2.5 breakpoints; check the current table at airnow.gov before quoting category names.

## AI-use statement

_Fill in honestly: which parts were drafted with AI help, and that every team member can explain all code and results.
The assignment requires you to be able to explain every part in the defence._
