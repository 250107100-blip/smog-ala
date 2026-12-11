"""Step 1b - download raw OpenAQ measurements from the public AWS archive.

The OpenAQ archive is an open S3 bucket with one gzipped CSV per station and day
(``location-<id>-<YYYYMMDD>.csv.gz``). It needs no API key and is not subject to
the API rate limits, so it is the right tool for a multi-year download.

    python -m src.fetch_openaq                       # all selected stations
    python -m src.fetch_openaq --start 2023-01-01    # shorter period

Files are saved untouched under data/raw/openaq/locationid=<id>/year=<Y>/month=<M>/
The script is resumable: files that already exist are skipped.

Equivalent AWS CLI command (if you prefer it, no account needed):
    aws s3 sync --no-sign-request \
        s3://openaq-data-archive/records/csv.gz/locationid=<ID>/ data/raw/openaq/locationid=<ID>/
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

from .config import END_DATE, START_DATE, get_paths
from .http_utils import make_session

BUCKET = "https://openaq-data-archive.s3.amazonaws.com"
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
KEY_DATE = re.compile(r"location-\d+-(\d{8})\.csv\.gz$")


def list_keys(session, prefix: str) -> list[tuple[str, int]]:
    """List all object keys under ``prefix`` (anonymous S3 ListObjectsV2 over HTTPS)."""
    keys: list[tuple[str, int]] = []
    token = None
    while True:
        params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        r = session.get(BUCKET + "/", params=params, timeout=60)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for c in root.findall("s:Contents", NS):
            keys.append((c.findtext("s:Key", namespaces=NS), int(c.findtext("s:Size", namespaces=NS))))
        if root.findtext("s:IsTruncated", default="false", namespaces=NS) != "true":
            break
        token = root.findtext("s:NextContinuationToken", namespaces=NS)
    return keys


def in_range(key: str, start: dt.date, end: dt.date) -> bool:
    m = KEY_DATE.search(key)
    if not m:
        return False
    d = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    return start <= d <= end


def download(session, key: str, size: int, dest_root) -> str:
    # keep the Hive-style folders: records/csv.gz/locationid=X/year=Y/month=M/file
    rel = key.split("csv.gz/", 1)[-1]
    dest = dest_root / rel
    if dest.exists() and dest.stat().st_size == size:
        return "skipped"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with session.get(f"{BUCKET}/{key}", stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1 << 16):
                fh.write(chunk)
    tmp.replace(dest)
    return "downloaded"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--start", default=START_DATE)
    ap.add_argument("--end", default=END_DATE)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    paths = get_paths(args.data_dir)
    stations_csv = paths.interim / "stations.csv"
    if not stations_csv.exists():
        print(f"{stations_csv} not found. Run `python -m src.discover_openaq` first.", file=sys.stderr)
        return 2
    stations = pd.read_csv(stations_csv)
    stations = stations[stations["selected"].astype(str).str.lower().isin(["true", "1", "yes"])]
    if stations.empty:
        print("No station has selected == True in stations.csv", file=sys.stderr)
        return 2

    start = dt.date.fromisoformat(args.start)
    # the archive is written ~72 h after each day, and we leave a margin
    end = min(dt.date.fromisoformat(args.end), dt.date.today() - dt.timedelta(days=7))
    session = make_session()
    manifest = []

    for _, st in stations.iterrows():
        loc = int(st["location_id"])
        prefix = f"records/csv.gz/locationid={loc}/"
        keys = [(k, s) for k, s in list_keys(session, prefix) if in_range(k, start, end)]
        if not keys:
            print(f"[{st['city']}] {st['name']} (id {loc}): no files in {start}..{end} "
                  f"- check the id on https://explore.openaq.org/locations/{loc}")
            continue
        stats = {"downloaded": 0, "skipped": 0, "failed": 0}
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(download, session, k, s, paths.raw_openaq): k for k, s in keys}
            for fut in as_completed(futs):
                try:
                    stats[fut.result()] += 1
                except Exception as exc:  # keep going, report at the end
                    stats["failed"] += 1
                    print(f"  failed {futs[fut]}: {exc}", file=sys.stderr)
        print(f"[{st['city']}] {st['name']} (id {loc}): {len(keys)} files -> {stats}")
        manifest += [dict(location_id=loc, key=k, size=s) for k, s in keys]

    pd.DataFrame(manifest).to_csv(paths.raw_openaq / "_manifest.csv", index=False)
    print(f"\nManifest written to {paths.raw_openaq / '_manifest.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
