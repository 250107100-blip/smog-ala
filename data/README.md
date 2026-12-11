# data/

Everything here is produced by the scripts; nothing is committed except `processed/`.

| Folder | Content | Created by |
|---|---|---|
| `raw/openaq/` | raw OpenAQ daily files (csv.gz), `_manifest.csv`, station JSON | `src.discover_openaq`, `src.fetch_openaq` |
| `raw/weather/` | raw Open-Meteo JSON (city x year) | `src.fetch_weather` |
| `interim/` | `stations.csv` (edit it!), cleaned hourly data, station summary | discover + `src.clean` |
| `processed/` | tables for the dashboard and the models | `src.run_pipeline` |
| `synthetic/` | invented data for a dry run only (never quote) | `src.synth` |

Raw files are never edited by hand. Licences: see README.md (OpenAQ varies by provider, Open-Meteo CC BY 4.0).
