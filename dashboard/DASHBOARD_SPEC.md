# Dashboard specification (Power BI or Tableau)

The pipeline writes tidy CSVs to `data/processed/`. Build the dashboard from those files only,
so that it can be rebuilt after every re-run. **Build it yourselves**: the defence will ask you
to explain every visual, filter and measure.

## Data files

| File | Grain (one row = ...) | Use |
|---|---|---|
| `dashboard_daily.csv` | city x day | main fact table: PM2.5, flags, weather, AQI category |
| `dashboard_hourly_profile.csv` | city x month x local hour | month-by-hour heatmap |
| `dashboard_stations.csv` | station | map and coverage table |
| `dashboard_forecast.csv` | city x target day x model | actual vs predicted (long format, ready for a legend) |
| `dashboard_forecast_scores.csv` | scope x model | test-period error table |

Relationships: join everything on `city`. In Power BI create a small `Cities` table
(`Cities = DISTINCT(dashboard_daily[city])`) and a `Calendar` table
(`Calendar = CALENDAR(MIN(dashboard_daily[date]), MAX(dashboard_daily[date]))`, mark it as the date table)
and relate both to the fact tables.

## Fixed visual rules (keep them in every chart)

- **Colour follows the entity**: Almaty = `#257de0` (blue), Astana = `#f47230` (orange). Never swap.
- Models: persistence grey `#8a8a8a`, climatology light grey `#bdbdbd`, ridge `#00b894`, gradient boosting `#6a4ce2`, actual = near-black.
- Magnitude (heatmap) = one blue ramp, light to dark. No rainbow scales.
- WHO guideline as a constant reference line at 15 ug/m3; label it.
- One y axis per chart. No dual-axis charts.
- Units in titles (ug/m3), and a footer: "Air quality: OpenAQ (licences vary by provider). Weather: Open-Meteo.com, CC BY 4.0."

## Page 1 - Overview ("How bad is it, and when?")

- **Slicers (top row):** City, Year, Season (`season`).
- **KPI cards:** average PM2.5, % days above the WHO guideline (`exceeds_who`), % days above 35.5 (`exceeds_usg`), worst day.
- **Line chart:** daily PM2.5 (`pm25_mean`) + 30-day moving average, by city, WHO line.
- **100 % stacked column by month:** share of days per `aqi_category`, ordered Good -> Hazardous.

## Page 2 - Seasons and hours

- **Matrix / heatmap** from `dashboard_hourly_profile`: rows = month, columns = `hour_local`, value = `pm25_median`, one city at a time (City slicer), colour = blue ramp.
- **Line chart:** median PM2.5 by `month` for both cities.
- **Bar:** weekday vs weekend (use `is_weekend`) - say in a text box why the difference is small or large.

## Page 3 - Weather drivers

- **Scatter:** `pm25_mean` (log axis) vs `temp_mean`; second scatter vs `wind_mean`; colour = city. Heating/non-heating slicer.
- **Box plot / column of medians:** PM2.5 by `wind_class`.
- **Tooltip page** (optional): day details (pressure, cloud, boundary-layer height).

## Page 4 - Stations

- **Map** from `dashboard_stations` (`lat`, `lon`), bubble size = `mean_pm25`, colour = city.
- **Table:** station, provider, `valid_days`, `share_flagged`, `share_days_over_who`. A text box explains that
  stations differ in sensor type (reference vs low-cost).

## Page 5 - Forecast

- **Line chart:** `actual` and `prediction` over `target_date` for the chosen `model_label` (slicer, single-select), filter `split = test`.
- **Table/bar:** `dashboard_forecast_scores` for `scope = all cities`: MAE, RMSE, R2, skill vs persistence.
- **Text box:** "Weather inputs are reanalysis, not a real forecast -> optimistic upper bound."

## Power BI measures (DAX)

```
Avg PM2.5        = AVERAGE ( dashboard_daily[pm25_mean] )
Days over WHO %  = AVERAGE ( dashboard_daily[exceeds_who] )
Days over 35.5 % = AVERAGE ( dashboard_daily[exceeds_usg] )
Worst day        = MAX ( dashboard_daily[pm25_mean] )
PM2.5 30d MA =
    AVERAGEX (
        DATESINPERIOD ( Calendar[Date], MAX ( Calendar[Date] ), -30, DAY ),
        CALCULATE ( AVERAGE ( dashboard_daily[pm25_mean] ) )
    )
Heating / non-heating ratio =
    DIVIDE (
        CALCULATE ( MEDIAN ( dashboard_daily[pm25_mean] ), dashboard_daily[season] = "Heating (Oct-Apr)" ),
        CALCULATE ( MEDIAN ( dashboard_daily[pm25_mean] ), dashboard_daily[season] = "Non-heating (May-Sep)" )
    )
```

## Tableau equivalents

- 30-day moving average: drag `pm25_mean` to Rows, right-click > Add Table Calculation > Moving Calculation, Average, previous 29 values.
- Heating ratio: `MEDIAN(IF [season]="Heating (Oct-Apr)" THEN [pm25_mean] END) / MEDIAN(IF [season]="Non-heating (May-Sep)" THEN [pm25_mean] END)`.
- Model selector: a parameter with the values of `model_label` and a calculated field `[model_label]=[Selected model]` used as a filter.
- Reference line: Analytics pane > Constant line = 15, label "WHO 24-h guideline".
- Interactivity: use filter actions (click a city or a month -> filters the other sheets).

## Deliverable

Save the `.pbix` (Power BI) or `.twbx` (Tableau, packaged) in `dashboard/`, **or** record a 2-3 minute screen
video of the interactions (change city, season and model) as `dashboard/demo.mp4`.
Keep a screenshot of each page in `dashboard/screenshots/` for the report.
