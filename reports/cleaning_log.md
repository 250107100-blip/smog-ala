# Cleaning log

Generated automatically by `src/clean.py` from the raw files. Each row is one problem found in the raw data and what was done about it.

## OpenAQ measurements

| # | Problem found | What was done | Rows affected | Rows before -> after |
|---|---|---|---:|---|
| 1 | Daily files read: 3,419; completely empty or unreadable files | Skipped (nothing to read) | 0 | 3,419 -> 3,419 |
| 2 | Raw rows loaded (all pollutants, all stations) | - | 0 | 293,784 -> 293,784 |
| 3 | Values that are not numbers (e.g. 'N/A', empty string) | Removed | 0 | 293,784 -> 293,784 |
| 4 | Timestamps are local time with a UTC offset, and the offset is not constant | Parsed each string with its own offset and converted to UTC. Local time is rebuilt later with the IANA zone Asia/Almaty (UTC+6 -> UTC+5 on 2024-03-01) | 293,784 | 293,784 -> 293,784 |
| 5 | Other pollutants share the same files (e.g. no2, o3) | Dropped: this project is about particulate matter | 196,275 | 293,784 -> 97,509 |
| 6 | PM readings in units other than ug/m3 | Dropped (not comparable) | 0 | 97,509 -> 97,509 |
| 7 | Exact duplicate rows (same station, sensor, time and value) | Kept one copy | 0 | 97,509 -> 97,509 |
| 8 | Same station, sensor and time reported twice with different values (files patched after the fact) | Replaced by the median of the reported values | 0 | 97,509 -> 97,509 |
| 9 | Sentinel codes such as -999 | Set to missing | 3,580 |  |
| 10 | Negative concentrations (physically impossible; sensor offset error) | Set to missing | 19 |  |
| 11 | Implausibly high values (> 1000 ug/m3 for PM2.5; sensor saturation) | Set to missing | 9,984 |  |
| 12 | Exact zeros (can be a sensor floor rather than real air) | Kept, only counted | 3,861 |  |
| 13 | Some sensors report every 5-10 minutes, others hourly | Aggregated everything to hourly means (n_obs keeps the number of readings) | 6,341 | 97,509 -> 75,537 |
| 14 | Stuck sensors: the same value for >= 8 consecutive hours | Set to missing | 151 |  |
| 15 | Isolated one-hour spikes (> 150 ug/m3 and >4x both neighbouring hours) | Set to missing; sustained pollution episodes are kept | 5 |  |
| 16 | Files of stations that are not in stations.csv with selected == True | Dropped | 0 | 75,537 -> 75,537 |
| 17 | Stations with fewer than 180 days that have >= 18 valid PM2.5 hours | Dropped the whole station | 2,395 | 75,537 -> 73,142 |

Notes:
- **Timestamps are local time with a UTC offset, and the offset is not constant**: offsets seen: +05:00 (284,113), +06:00 (9,671); unparsable timestamps removed: 0
- **Other pollutants share the same files**: relativehumidity: 49,707, temperature: 49,707, um003: 49,707, pm1: 47,154
- **Exact zeros**: zeros are valid for low-resolution reference monitors in clean air
- **Some sensors report every 5-10 minutes, others hourly**: timestamp convention (start vs end of the hour) differs between providers and is not corrected; see limitations in the README
- **Stuck sensors: the same value for >= 8 consecutive hours**: sensitivity of the threshold (hours -> flagged readings): 6 h -> 169, 8 h -> 151, 12 h -> 151, 24 h -> 151
- **Isolated one-hour spikes**: the rule needs both neighbours, so real multi-hour smog episodes are not touched
- **Stations with fewer than 180 days that have >= 18 valid PM2.5 hours**: dropped location ids: 6398066, 6439740, 6470061

## Open-Meteo weather (ERA5)

| # | Problem found | What was done | Rows affected | Rows before -> after |
|---|---|---|---:|---|
| 1 | Raw hourly rows loaded (all cities) | - | 0 | 103,680 -> 103,680 |
| 2 | Duplicate hours (city, timestamp) | Kept first | 0 | 103,680 -> 103,680 |
| 3 | relative_humidity_2m outside [0, 100] (physically impossible) | Clipped to the valid range | 0 |  |
| 4 | cloud_cover outside [0, 100] (physically impossible) | Clipped to the valid range | 0 |  |
| 5 | temperature_2m outside [-60, 55] (physically impossible) | Set to missing | 0 |  |
| 6 | surface_pressure outside [600, 1100] (physically impossible) | Set to missing | 0 |  |
| 7 | wind_speed_10m outside [0, 60] (physically impossible) | Set to missing | 0 |  |
| 8 | Wind direction is an angle (359 deg and 1 deg are neighbours); averaging it is wrong | Converted to u/v flow components, which can be averaged | 103,680 |  |
| 9 | Missing hourly values (nulls or missing hours) | Linear interpolation for gaps up to 3 h; longer gaps stay missing | 8,736 |  |
| 10 | Values actually filled by interpolation | - | 6 |  |

Notes:
- **Missing hourly values**: missing before filling -> boundary_layer_height: 8736
