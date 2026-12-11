# Defence preparation: questions you should be able to answer

Each member answers about their own part. Short answers; point to the file.

## Data and wrangling
- Why this topic and these sources? Which station choices did you make or change in `stations.csv`, and why?
- Why read the files as text first? (so that `N/A`, `-999` are seen, not silently converted) -> `clean.py: read_openaq_raw`
- What did you do with `-999`, negative values, > 1000 ug/m3? Why set to missing and not to zero or the mean?
- How does the stuck-sensor rule work and how sensitive is it? (log note with 6/8/12/24 h)
- Why only flag *isolated* spikes? (a real smog episode lasts hours; the rule needs both neighbours to be much lower)
- Why hourly means for 10-minute sensors? Why median across stations?
- What happened on 2024-03-01 and how is it handled? (UTC+6 -> UTC+5; parse with offsets, local days with the IANA zone)
- Why convert wind direction to u/v? (circular variable)

## Analysis
- What is a correlation, and what does Spearman add over Pearson? (rank-based, robust to skew)
- Why is the naive p-value misleading here? (autocorrelation -> far fewer independent days)
- What is Cliff's delta / the block bootstrap / HAC standard errors, in one sentence each?
- Interpret one regression coefficient in plain words. What is VIF and what did you find?
- Why a chi-square test for "bad days", and what does it not tell you?
- Temperature correlates with PM2.5: is it the weather or the heating? (both; regression with the heating flag separates part of it)

## Dashboard
- Walk through one filter and one KPI: what does it compute (DAX or calculated field)?
- Why is colour fixed per city? Why a log axis in the scatter? Why no dual axis?

## Forecast
- Why a chronological split and not a random one? (leakage: neighbouring days are almost the same)
- What are the baselines for, and what is "skill vs persistence"?
- What would change if tomorrow's weather came from a real forecast? (lower skill: ours is an upper bound)
- What does permutation importance show and not show?
- Where does the model fail? (heating-season spikes; see the seasonal MAE table)

## Practical
- Can you run `python -m src.run_pipeline` live? (have the processed data ready as a backup)
- Time: 15 min talk + 5 min Q&A. Rehearse twice with a timer.
