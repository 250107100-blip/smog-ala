# Report template (3-5 pages)

Fill every `[...]` from `reports/results_summary.md` and `reports/tables/` of the **real-data** run.
Write the interpretation sentences yourselves. Delete this paragraph.

## Title
Smog in Almaty and Astana: what the weather explains, and what it does not

_Team, course, date._

## 1. Problem and audience (about 0.3 page)
- Why this problem matters locally: [your words].
- Audience: environmental departments of the Almaty and Astana administrations, and residents.
- Questions: [4 questions from the README].
- Why we chose this data: [your words].

## 2. Data (0.5 page)
- Table of sources with access method and licence (copy from README), the stations used per city and their providers
  (`reports/tables/station_summary.csv`), the period and coverage (`reports/tables/coverage.csv`).
- Why two sources and how they are joined (city + local day).

## 3. Wrangling: what was wrong and what we did (0.8 page)
- Take the 5-6 most important rows from `reports/cleaning_log.md` with their real counts: [duplicates, conflicts,
  sentinels/negatives, stuck sensors, spikes, sub-hourly aggregation, time-zone change].
- One figure or table: before/after of a flagged stretch (notebook 01, section 3).
- Decisions you could have made differently and why you did not (e.g. stuck-sensor threshold, sensitivity table).

## 4. Analysis (1.2 pages)
- Figure 01 (seasonal cycle) and 02 (time series): [what you see].
- Table: `descriptive.csv` and `heating_vs_non.csv`: ratio of medians, Cliff's delta, bootstrap CI. [interpretation]
- Figure 04/05/06 (weather relations, correlations, wind classes): [which weather conditions go with smog].
- Regression (`regression.csv`): effects in % per 1 SD and for the heating flag; diagnostics (Durbin-Watson, VIF).
- **What these results do not show**: [association vs cause; temperature = weather + heating; reanalysis, not station weather].

## 5. Dashboard (0.3 page)
- Screenshot(s) of the key page(s); filters, KPIs, how a user would use it.

## 6. Advanced part: forecasting tomorrow's PM2.5 (0.8 page)
- Question, design (chronological split, baselines, ablation), why this method fits the story.
- Figure 08 (scores) and 07 (forecast): [skill vs persistence on the test period].
- Figure 09 (importance): [what the model relies on].
- Validity checks and limits: [optimistic reanalysis weather, winter errors, no leakage].

## 7. Recommendations (0.3 page)
Each recommendation must follow from a result above:
1. [e.g. issue health alerts using the forecast, if skill is useful for bad days: cite PR-AUC / F1]
2. [e.g. target measures at the heating season and cold, calm days: cite the ratio and wind result]
3. [e.g. improve monitoring coverage if stations disagree strongly: cite station differences]

## 8. Limitations and reproducibility (0.2 page)
- Limitations (README list). Repository link, how to run, data licences, AI-use statement.

## References
OpenAQ (providers of each station), Open-Meteo.com (CC BY 4.0), WHO global air quality guidelines 2021,
US EPA AQI breakpoints, ERA5 (Hersbach et al., 2020).
