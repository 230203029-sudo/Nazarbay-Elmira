"""Download the public KOREM snapshot used in this project.

No login, credentials, or private endpoints are used. Running this file refreshes
the snapshot, so save the delivered version if exact reproduction is required.
"""
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from datetime import datetime
from zoneinfo import ZoneInfo
import csv
import hashlib
import json

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "sources" / "raw"
BASE = "https://portal.korem.kz"
START, END = "2025-01-01", "2025-12-31"


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    snapshot_date = datetime.now(ZoneInfo("Asia/Almaty")).date().isoformat()
    manifest = []
    payloads = {}
    for zone_id in (1, 2):
        for endpoint, granularity, suffix in (
            ("series", "hour", "hourly_volumes"),
            ("weighted-prices", "hour", "hourly_prices"),
            ("series", "day", "daily_control"),
            ("totals", None, "annual_control"),
            ("uncovered", "hour", "hour_profile_control"),
        ):
            query = dict(zoneId=zone_id, torgNameId=4, **{"from": START, "to": END})
            if granularity:
                query["granularity"] = granularity
            url = f"{BASE}/api/ct/{endpoint}?{urlencode(query)}"
            filename = f"zone{zone_id}_{suffix}_2025.json"
            req = Request(url, headers={"User-Agent": "Academic data analysis; public KOREM portal"})
            with urlopen(req, timeout=90) as response:
                original = response.read()
            data = json.loads(original)
            (RAW / filename).write_bytes(original)
            payloads[(zone_id, suffix)] = data
            manifest.append({
                "file": f"sources/raw/{filename}", "url": url,
                "download_date": snapshot_date,
                "retrieved_at": datetime.now(ZoneInfo("Asia/Almaty")).isoformat(),
                "sha256": hashlib.sha256(original).hexdigest(),
                "records": len(data) if isinstance(data, list) else 1,
                "description": suffix,
            })
            print(filename, manifest[-1]["records"])
    with (ROOT / "source_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(manifest[0]))
        w.writeheader(); w.writerows(manifest)
    records = []
    for zone_id, zone_name in ((1, "North-South"), (2, "West")):
        prices = {r["dt"]: r["price"] for r in payloads[(zone_id, "hourly_prices")]}
        for row in payloads[(zone_id, "hourly_volumes")]:
            records.append({
                "dt": row["dt"], "zone_id": zone_id, "zone": zone_name,
                "market_id": 4, "market": "CT for EPO",
                "demand": row["demand"], "supply": row["supply"], "deal": row["deal"],
                "price": prices.get(row["dt"]), "volume_unit": "thousand kWh",
                "price_unit": "KZT per kWh", "download_date": snapshot_date,
                "volume_source_file": f"sources/raw/zone{zone_id}_hourly_volumes_2025.json",
                "price_source_file": f"sources/raw/zone{zone_id}_hourly_prices_2025.json",
            })
    with (ROOT / "data_raw.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]))
        w.writeheader(); w.writerows(records)
    print("Raw observations:", len(records))


if __name__ == "__main__":
    main()
