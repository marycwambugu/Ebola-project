"""EbolaGuard API.

Run from the project root:
    pip install -r requirements.txt
    python etl/load_data.py          # builds ebolaguard.db
    uvicorn app.main:app --reload    # then open http://127.0.0.1:8000/docs
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from app import llm
from app.logic import FEVER_THRESHOLD_C, adjust_for_ambient, alert_level, is_fever

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "ebolaguard.db"

app = FastAPI(
    title="EbolaGuard",
    description="Wearable temperature monitoring + 2026 Bundibugyo outbreak data (DRC).",
    version="0.1.0",
)


@contextmanager
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def rows(cursor):
    return [dict(r) for r in cursor.fetchall()]


# ---------------------------------------------------------------- models

class ReadingIn(BaseModel):
    device_id: str = Field(..., examples=["microbit-01"])
    temp_c: float = Field(..., ge=20, le=45, description="Sensor temperature in °C")
    ambient_temp_c: float | None = Field(None, ge=-30, le=60, description="Outdoor temperature, if known")


class ReadingOut(BaseModel):
    reading_id: int
    device_id: str
    raw_temp_c: float
    adjusted_temp_c: float
    is_fever: bool
    alert: str | None          # None, "fever" or "sustained_fever"
    beep: bool                 # tells the device whether to sound the buzzer


# ---------------------------------------------------------------- wearable endpoints

@app.post("/readings", response_model=ReadingOut, tags=["wearable"])
def create_reading(reading: ReadingIn):
    adjusted = adjust_for_ambient(reading.temp_c, reading.ambient_temp_c)
    fever = is_fever(adjusted)

    with db() as con:
        con.execute("INSERT OR IGNORE INTO devices (device_id) VALUES (?)", (reading.device_id,))
        cur = con.execute(
            """INSERT INTO readings (device_id, raw_temp_c, ambient_temp_c, adjusted_temp_c, is_fever)
               VALUES (?, ?, ?, ?, ?)""",
            (reading.device_id, reading.temp_c, reading.ambient_temp_c, adjusted, int(fever)),
        )
        reading_id = cur.lastrowid

        recent = con.execute(
            "SELECT is_fever FROM readings WHERE device_id = ? ORDER BY reading_id DESC LIMIT 3",
            (reading.device_id,),
        ).fetchall()
        level = alert_level([bool(r[0]) for r in reversed(recent)])

        if level:
            con.execute(
                "INSERT INTO alerts (reading_id, device_id, level, message) VALUES (?, ?, ?, ?)",
                (reading_id, reading.device_id, level,
                 f"{reading.device_id}: {adjusted:.1f} °C (threshold {FEVER_THRESHOLD_C} °C)"),
            )

    return ReadingOut(
        reading_id=reading_id, device_id=reading.device_id, raw_temp_c=reading.temp_c,
        adjusted_temp_c=adjusted, is_fever=fever, alert=level, beep=level is not None,
    )


@app.get("/devices/{device_id}/readings", tags=["wearable"])
def device_readings(device_id: str, limit: int = Query(50, le=1000)):
    with db() as con:
        data = rows(con.execute(
            "SELECT * FROM readings WHERE device_id = ? ORDER BY reading_id DESC LIMIT ?",
            (device_id, limit),
        ))
    if not data:
        raise HTTPException(404, f"No readings for device '{device_id}'")
    return data


@app.get("/alerts", tags=["wearable"])
def list_alerts(only_open: bool = True):
    sql = "SELECT * FROM alerts" + (" WHERE acknowledged = 0" if only_open else "") + " ORDER BY alert_id DESC"
    with db() as con:
        return rows(con.execute(sql))


@app.post("/alerts/{alert_id}/ack", tags=["wearable"])
def acknowledge_alert(alert_id: int):
    with db() as con:
        cur = con.execute("UPDATE alerts SET acknowledged = 1 WHERE alert_id = ?", (alert_id,))
    if cur.rowcount == 0:
        raise HTTPException(404, "Alert not found")
    return {"alert_id": alert_id, "acknowledged": True}


# ---------------------------------------------------------------- outbreak endpoints

@app.get("/outbreak/summary", tags=["outbreak"])
def outbreak_summary():
    with db() as con:
        latest = con.execute(
            """SELECT report_date, cum_confirmed, cum_deaths,
                      ROUND(100.0 * cum_deaths / cum_confirmed, 1) AS cfr_pct
               FROM national_daily WHERE cum_confirmed IS NOT NULL
               ORDER BY report_date DESC LIMIT 1"""
        ).fetchone()
        zones = con.execute(
            "SELECT COUNT(DISTINCT zone_id) FROM zone_daily WHERE cum_confirmed > 0"
        ).fetchone()[0]
    return {**dict(latest), "health_zones_affected": zones,
            "source": "INRB-UMIE/BDBV2026-Data (DRC INSP sitreps)"}


@app.get("/outbreak/zones", tags=["outbreak"])
def outbreak_zones(province: str | None = None, limit: int = Query(20, le=100)):
    sql = """
        WITH latest AS (
            SELECT zone_id, MAX(report_date) AS d FROM zone_daily
            WHERE cum_confirmed IS NOT NULL GROUP BY zone_id)
        SELECT z.name AS zone, z.province, zd.report_date, zd.cum_confirmed, zd.cum_deaths
        FROM latest l
        JOIN zone_daily zd ON zd.zone_id = l.zone_id AND zd.report_date = l.d
        JOIN health_zones z ON z.zone_id = zd.zone_id
        WHERE (:province IS NULL OR z.province = :province)
        ORDER BY zd.cum_confirmed DESC LIMIT :limit"""
    with db() as con:
        return rows(con.execute(sql, {"province": province, "limit": limit}))


@app.get("/outbreak/zones/{zone}/timeseries", tags=["outbreak"])
def zone_timeseries(zone: str):
    with db() as con:
        data = rows(con.execute(
            """SELECT zd.report_date, zd.cum_confirmed, zd.cum_deaths
               FROM zone_daily zd JOIN health_zones z USING (zone_id)
               WHERE z.name = ? COLLATE NOCASE ORDER BY zd.report_date""",
            (zone,),
        ))
    if not data:
        raise HTTPException(404, f"Unknown health zone '{zone}'")
    return data


@app.get("/outbreak/national/timeseries", tags=["outbreak"])
def national_timeseries():
    with db() as con:
        return rows(con.execute("SELECT * FROM national_daily ORDER BY report_date"))


# ---------------------------------------------------------------- LLM endpoints

class Question(BaseModel):
    question: str = Field(..., min_length=3, max_length=500,
                          examples=["Which 5 health zones in Nord-Kivu have the highest death rate?"])


@app.post("/ask", tags=["llm"])
def ask_the_data(q: Question):
    """Ask a plain-English question; Claude writes SQL, it runs read-only, Claude explains the result."""
    try:
        return llm.ask(q.question, DB_PATH)
    except llm.LLMUnavailable as e:
        raise HTTPException(503, str(e))
    except llm.UnsafeSQL as e:
        raise HTTPException(422, f"Couldn't build a valid query: {e}")


@app.get("/alerts/{alert_id}/explain", tags=["llm"])
def explain_alert(alert_id: int):
    """Plain-language message for an alert (LLM if a key is set, otherwise a template)."""
    with db() as con:
        alert = con.execute("SELECT * FROM alerts WHERE alert_id = ?", (alert_id,)).fetchone()
        if alert is None:
            raise HTTPException(404, "Alert not found")
        recent = rows(con.execute(
            """SELECT adjusted_temp_c, recorded_at FROM readings
               WHERE device_id = ? AND reading_id <= ? ORDER BY reading_id DESC LIMIT 5""",
            (alert["device_id"], alert["reading_id"]),
        ))
    message, source = llm.explain_alert(dict(alert), list(reversed(recent)))
    return {"alert_id": alert_id, "level": alert["level"], "message": message, "source": source}
