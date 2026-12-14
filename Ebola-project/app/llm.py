"""LLM features for EbolaGuard, using Claude via the Anthropic API.

1. ask(question)       plain English -> SQL -> run it (read-only) -> plain-English answer
2. explain_alert(...)  turns a fever alert into a short message for the wearer / health worker

Setup:
    pip install anthropic
    export ANTHROPIC_API_KEY=sk-ant-...        (Windows PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-...")
    export EBOLAGUARD_MODEL=claude-haiku-5-5   (optional: cheaper; default is claude-sonnet-5-5)

Without a key, explain_alert falls back to a template message and /ask returns 503,
so the rest of the app keeps working.
"""
import os
import re
import sqlite3
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_ROWS = 200


class LLMUnavailable(RuntimeError):
    pass


class UnsafeSQL(ValueError):
    pass


def get_client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LLMUnavailable("Set ANTHROPIC_API_KEY to use the LLM features.")
    try:
        import anthropic
    except ImportError as e:
        raise LLMUnavailable("Run: pip install anthropic") from e
    return anthropic.Anthropic()


def _chat(client, system, user, max_tokens=800):
    msg = client.messages.create(
        model=os.environ.get("EBOLAGUARD_MODEL", DEFAULT_MODEL),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(block.text for block in msg.content if block.type == "text").strip()


# ------------------------------------------------------------------ 1. ask the data

SCHEMA_GUIDE = """SQLite database for the 2026 Bundibugyo Ebola outbreak (DRC) plus wearable data.

health_zones(zone_id INTEGER, name TEXT, province TEXT)
zone_daily(zone_id INTEGER, report_date TEXT 'YYYY-MM-DD', cum_confirmed INTEGER, cum_deaths INTEGER)
    -- CUMULATIVE counts per health zone per sitrep day; NULL = not reported that day.
    -- New cases over a period = later cumulative minus earlier cumulative.
    -- A zone's current total = its value on its latest report_date.
national_daily(report_date TEXT, cum_confirmed INTEGER, cum_deaths INTEGER)
    -- official national cumulative totals; prefer these for country-wide numbers.
devices(device_id TEXT, label TEXT, created_at TEXT)
readings(reading_id, device_id, recorded_at, raw_temp_c, ambient_temp_c, adjusted_temp_c, is_fever 0/1)
alerts(alert_id, reading_id, device_id, created_at, level 'fever'|'sustained_fever', message, acknowledged 0/1)

Provinces include Ituri, Nord-Kivu, Haut-Uele, Tshopo, Bas-Uele, Nord-Ubangi, Sud-Kivu, Sud-Ubangi.
CFR (case fatality ratio) = deaths / confirmed cases."""

SQL_SYSTEM = f"""You turn questions into ONE SQLite SELECT query.
{SCHEMA_GUIDE}

Rules:
- Output only the query inside <sql></sql> tags. No explanation.
- Read-only: a single SELECT (CTEs with WITH are fine). Never modify data.
- Use LIMIT {MAX_ROWS} or less.
- If the question can't be answered from these tables, output <sql>NONE</sql>."""

ANSWER_SYSTEM = """You are EbolaGuard's data assistant. Answer the user's question using ONLY the
query results provided. Be concise (2-5 sentences), give the key numbers, and mention the data
date when relevant. If the results are empty or don't answer the question, say so plainly.
Don't speculate beyond the data, and don't give medical diagnoses."""


def extract_sql(text):
    match = re.search(r"<sql>(.*?)</sql>", text, re.S | re.I)
    return (match.group(1) if match else text).strip().rstrip(";").strip()


def _read_only_authorizer(action, *_):
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    # CTEs (WITH ...) and recursive queries need these too in some SQLite versions
    allowed |= {getattr(sqlite3, n) for n in ("SQLITE_RECURSIVE",) if hasattr(sqlite3, n)}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def run_safe_sql(db_path, sql):
    """Run model-written SQL on a read-only connection that also refuses anything but SELECT."""
    if not re.match(r"^\s*(select|with)\b", sql, re.I) or ";" in sql:
        raise UnsafeSQL("Only a single SELECT statement is allowed.")
    con = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    con.set_authorizer(_read_only_authorizer)
    try:
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchmany(MAX_ROWS)]
    except sqlite3.DatabaseError as e:
        raise UnsafeSQL(f"Query failed: {e}") from e
    finally:
        con.close()


def ask(question, db_path, client=None):
    client = client or get_client()
    sql = extract_sql(_chat(client, SQL_SYSTEM, question, max_tokens=600))
    if sql.upper() == "NONE":
        return {"question": question, "sql": None, "rows": [],
                "answer": "I can't answer that from the EbolaGuard data."}

    try:
        rows = run_safe_sql(db_path, sql)
    except UnsafeSQL as first_error:
        # one retry: show the model its error
        retry = f"{question}\n\nYour previous query failed:\n{sql}\nError: {first_error}\nFix it."
        sql = extract_sql(_chat(client, SQL_SYSTEM, retry, max_tokens=600))
        rows = run_safe_sql(db_path, sql)

    answer = _chat(client, ANSWER_SYSTEM,
                   f"Question: {question}\n\nSQL used:\n{sql}\n\nResults ({len(rows)} rows):\n{rows[:50]}")
    return {"question": question, "sql": sql, "rows": rows, "answer": answer}


# ------------------------------------------------------------------ 2. explain alerts

ALERT_SYSTEM = """You write short alert messages for EbolaGuard, a student wearable that flags fever.
Audience: the wearer and a community health worker. 3-4 plain sentences:
what was detected (temperature and whether it's sustained), that this is a screening device and
NOT a diagnosis, and a clear next step: re-check with a proper thermometer, and if the fever is confirmed
- especially after travel to an affected area or contact with a sick person - avoid close contact
and call the local health authority or a clinic before going in. Calm tone, no alarmism."""


def template_alert_message(alert, readings):
    temps = ", ".join(f"{r['adjusted_temp_c']:.1f}" for r in readings)
    kind = "a sustained fever" if alert["level"] == "sustained_fever" else "a high temperature"
    return (f"EbolaGuard detected {kind} on {alert['device_id']} (recent readings: {temps} °C). "
            "This is a screening device, not a diagnosis. Re-check with a proper thermometer. "
            "If the fever is confirmed, avoid close contact and call your local health authority "
            "or clinic before going in, especially after travel to an affected area or contact with a sick person.")


def explain_alert(alert, readings, client=None):
    """Returns (message, source) where source is 'llm' or 'template'."""
    try:
        client = client or get_client()
    except LLMUnavailable:
        return template_alert_message(alert, readings), "template"
    facts = (f"Alert level: {alert['level']}\nDevice: {alert['device_id']}\nTime: {alert['created_at']}\n"
             "Recent adjusted temperatures (oldest first, °C): "
             + ", ".join(f"{r['adjusted_temp_c']:.1f}" for r in readings)
             + "\nFever threshold: 38.0 °C")
    return _chat(client, ALERT_SYSTEM, facts, max_tokens=300), "llm"
