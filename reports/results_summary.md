# Results summary (auto-generated)

Every number below is read from the tables in `reports/tables/` produced by the last run.

## Data coverage

- **Almaty**: 2021-01-01 to 2026-12-01; PM2.5 available on 577 of 2,161 days (27%); median 1 station(s) per day.
- **Astana**: 2021-01-01 to 2026-12-01; PM2.5 available on 607 of 2,161 days (28%); median 1 station(s) per day.

## Seasonality

- **Almaty**: median daily PM2.5 = 42.9 ug/m3 in the heating season vs 11.9 outside it; 89% vs 32% of days exceed the WHO 24-h guideline (15); 61% vs 2% exceed 35.5.
- **Astana**: median daily PM2.5 = 15.1 ug/m3 in the heating season vs 10.6 outside it; 51% vs 22% of days exceed the WHO 24-h guideline (15); 15% vs 3% exceed 35.5.

## Heating season vs the rest (Mann-Whitney, effect size, block-bootstrap CI)

- **Almaty**: ratio of medians 3.6x; Cliff's delta 0.79; median difference 22.9 to 41.3 ug/m3 (95 % block-bootstrap CI). The naive p-value is not quoted because days are autocorrelated.
- **Astana**: ratio of medians 1.4x; Cliff's delta 0.31; median difference 1.7 to 8.0 ug/m3 (95 % block-bootstrap CI). The naive p-value is not quoted because days are autocorrelated.

## Regression: log(PM2.5) ~ weather + heating flag (HAC standard errors)

- **Almaty**: heating season: +51 % (p=0.010); +1 SD wind speed: -11 % (p=0.004); +1 SD temperature: -48 % (p=0.000); rainy day: -29 % (p=0.000)
- **Astana**: heating season: +20 % (p=0.140); +1 SD wind speed: -26 % (p=0.000); +1 SD temperature: -21 % (p=0.000); rainy day: -11 % (p=0.028)

  - Almaty: R2 = 0.63, Durbin-Watson = 0.93 (values far below 2 = autocorrelated residuals, hence HAC errors), max VIF = 4.3 (temp_mean).
  - Astana: R2 = 0.45, Durbin-Watson = 1.06 (values far below 2 = autocorrelated residuals, hence HAC errors), max VIF = 4.3 (temp_mean).

## Forecasting tomorrow's PM2.5 (test period, all cities)

- Persistence (yesterday): MAE 6.0, RMSE 9.1, R2 0.63; MAE skill vs persistence +0%.
- Monthly climatology: MAE 14.6, RMSE 18.6, R2 -0.55; MAE skill vs persistence -142%.
- Ridge, history only: MAE 8.0, RMSE 10.2, R2 0.53; MAE skill vs persistence -32%.
- Ridge + weather: MAE 9.4, RMSE 11.1, R2 0.45; MAE skill vs persistence -57%.
- Gradient boosting + weather: MAE 9.0, RMSE 13.2, R2 0.22; MAE skill vs persistence -49%.

Top features of the boosted model (permutation importance): PM2.5 today, Boundary-layer height (tomorrow), PM2.5 7-day mean, Mean temperature (tomorrow), Heating season (tomorrow).

Caveat: tomorrow's weather comes from reanalysis, not from a forecast, so the weather models are an optimistic upper bound.
