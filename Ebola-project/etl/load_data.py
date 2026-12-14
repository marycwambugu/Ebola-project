"""Build ebolaguard.db from the CSVs in data/raw.

Usage:  python etl/load_data.py            (from the project root)

Source: INRB-UMIE/BDBV2026-Data (GitHub), transcribed from DRC INSP daily sitreps.
Counts are cumulative confirmed cases/deaths per health zone per day.
"""
import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB_PATH = ROOT / "ebolaguard.db"

# Sitrep spellings that differ from the health-zone shapefile
ZONE_FIXES = {
    "Gethy": "Gety",
    "Nia-Nia": "Nia Nia",
    "Miti-Murhesa": "Miti Murhesa",
    "Makiso-Kisangani": "Makiso Kisangani",
    "Lubunga": "Lubunga (Tshopo)",   # the Kisangani-area Lubunga, not Kasaï-Central
    "Rumba": "Rimba",
}


def to_int(value):
    """'ND', 'NA', '' and transcription typos (e.g. '1]') mean 'not reported' -> NULL."""
    try:
        return int(float((value or "").strip()))
    except ValueError:
        return None


def read_csv(name):
    with open(RAW / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build(db_path=DB_PATH):
    if Path(db_path).exists():
        Path(db_path).unlink()
    con = sqlite3.connect(db_path)
    con.executescript((ROOT / "sql" / "schema.sql").read_text())

    # zone -> province lookup from the health-zone shapefile attributes
    province_of = {r["zone"]: r["province"] for r in read_csv("health_zones.csv")}

    cases = read_csv("insp_sitrep__cumulative_confirmed_cases__daily.csv")
    deaths = read_csv("insp_sitrep__cumulative_confirmed_deaths__daily.csv")

    zone_ids = {}
    for row in cases + deaths:
        name = row["nom"].strip()
        if name in zone_ids or name in {"", "NA"}:
            continue
        canonical = ZONE_FIXES.get(name, name)
        cur = con.execute(
            "INSERT INTO health_zones (name, province) VALUES (?, ?)",
            (name, province_of.get(canonical)),
        )
        zone_ids[name] = cur.lastrowid

    daily = {}
    for row in cases:
        if row["nom"] in zone_ids:
            daily.setdefault((zone_ids[row["nom"]], row["date"]), [None, None])[0] = to_int(row["cumulative_confirmed_cases"])
    for row in deaths:
        if row["nom"] in zone_ids:
            daily.setdefault((zone_ids[row["nom"]], row["date"]), [None, None])[1] = to_int(row["cumulative_confirmed_deaths"])
    con.executemany(
        "INSERT INTO zone_daily VALUES (?, ?, ?, ?)",
        [(z, d, c, k) for (z, d), (c, k) in daily.items()],
    )

    nat = {}
    for row in read_csv("insp_sitrep__national_cumulative_confirmed_cases__daily.csv"):
        nat.setdefault(row["date"], [None, None])[0] = to_int(row["national_cumulative_confirmed_cases"])
    for row in read_csv("insp_sitrep__national_cumulative_confirmed_deaths__daily.csv"):
        nat.setdefault(row["date"], [None, None])[1] = to_int(row["national_cumulative_confirmed_deaths"])
    con.executemany("INSERT INTO national_daily VALUES (?, ?, ?)", [(d, c, k) for d, (c, k) in nat.items()])

    con.commit()
    n_zones = con.execute("SELECT COUNT(*) FROM health_zones").fetchone()[0]
    n_rows = con.execute("SELECT COUNT(*) FROM zone_daily").fetchone()[0]
    latest = con.execute("SELECT * FROM national_daily ORDER BY report_date DESC LIMIT 1").fetchone()
    con.close()
    print(f"Built {db_path.name}: {n_zones} health zones, {n_rows} zone-day rows")
    print(f"Latest national total ({latest[0]}): {latest[1]:,} confirmed cases, {latest[2]:,} deaths")


if __name__ == "__main__":
    build()
