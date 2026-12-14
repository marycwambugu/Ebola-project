-- EbolaGuard SQLite schema
-- Two halves: (1) public outbreak data, aggregated by health zone (no patient-level data)
--             (2) wearable readings from micro:bit devices and the alerts they trigger

PRAGMA foreign_keys = ON;

-- ---------- Outbreak data (2026 Bundibugyo outbreak, DRC) ----------

CREATE TABLE IF NOT EXISTS health_zones (
    zone_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE,
    province  TEXT                      -- NULL if the zone could not be matched
);

-- One row per health zone per sitrep date (cumulative counts, as published)
CREATE TABLE IF NOT EXISTS zone_daily (
    zone_id           INTEGER NOT NULL REFERENCES health_zones(zone_id),
    report_date       TEXT    NOT NULL,          -- ISO yyyy-mm-dd
    cum_confirmed     INTEGER,                   -- NULL = not reported that day
    cum_deaths        INTEGER,
    PRIMARY KEY (zone_id, report_date)
);

-- National totals as printed in the sitreps (these do not always equal the sum of zones)
CREATE TABLE IF NOT EXISTS national_daily (
    report_date    TEXT PRIMARY KEY,
    cum_confirmed  INTEGER,
    cum_deaths     INTEGER
);

-- ---------- Wearable side ----------

CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT PRIMARY KEY,               -- e.g. micro:bit serial name "zavog"
    label       TEXT,                           -- e.g. "Volunteer 3"
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS readings (
    reading_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id      TEXT NOT NULL REFERENCES devices(device_id),
    recorded_at    TEXT NOT NULL DEFAULT (datetime('now')),
    raw_temp_c     REAL NOT NULL,               -- what the sensor reported
    ambient_temp_c REAL,                        -- outdoor/weather temperature, if known
    adjusted_temp_c REAL NOT NULL,              -- after ambient correction
    is_fever       INTEGER NOT NULL CHECK (is_fever IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_readings_device_time ON readings(device_id, recorded_at);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    reading_id   INTEGER NOT NULL REFERENCES readings(reading_id),
    device_id    TEXT NOT NULL REFERENCES devices(device_id),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    level        TEXT NOT NULL CHECK (level IN ('fever', 'sustained_fever')),
    message      TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0
);
