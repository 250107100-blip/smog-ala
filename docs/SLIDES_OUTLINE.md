# Slides outline (15 minutes = about 12 slides, about 1 minute each)

Use one message per slide as the title (a sentence, not a topic). Figures come from `reports/figures/`
(real-data run), dashboard screenshots from `dashboard/screenshots/`.

| # | Slide title (message) | Content | Who | Time |
|---|---|---|---|---|
| 1 | Winter smog is a local health problem we can measure | title, team, audience, one striking number from the data | A | 0:45 |
| 2 | We asked four questions | the 4 questions; why we chose this data (your reason) | A | 0:45 |
| 3 | Two raw sources, combined by city and day | sources, licences, stations, period, coverage | A | 1:00 |
| 4 | The raw data was messy: here is what we fixed | 5-6 cleaning-log rows with counts; before/after figure | A | 1:30 |
| 5 | Heating season multiplies PM2.5 | fig 01 + ratio of medians, Cliff's delta, bootstrap CI | B | 1:15 |
| 6 | Cold, still air is the worst air | fig 04 / 06 (+ 05) | B | 1:15 |
| 7 | How much is explained, and what is not | regression effects, caveats (association, autocorrelation) | B | 1:15 |
| 8 | The dashboard: explore it yourself | live demo or 30 s video: city, season, model filters | C | 1:30 |
| 9 | Advanced part: can we forecast tomorrow? | design: split, baselines, models, ablation | C | 1:15 |
| 10 | Weather helps beyond yesterday's smog | fig 08 + 07; skill vs persistence | C | 1:30 |
| 11 | What we recommend | 3 recommendations, each tied to a result | all | 1:15 |
| 12 | Limits and what we would do next | limitations; next step (real weather forecasts, district level) | all | 1:00 |

Total about 14:30, leaving a small margin. **Rehearse with a timer.** Prepare a backup slide for the cleaning log
and one for the model settings (for the Q&A).
