"""SQLite schema and connection helpers."""

from __future__ import annotations

import logging
import os
import sqlite3
from pathlib import Path

log = logging.getLogger(__name__)

DB_PATH = os.getenv("ITAM_DB", "data/itam.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_no TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE,
    department  TEXT NOT NULL,
    location    TEXT NOT NULL DEFAULT '',
    active      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS devices (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_tag     TEXT NOT NULL UNIQUE,
    serial        TEXT NOT NULL UNIQUE,
    device_type   TEXT NOT NULL CHECK (device_type IN ('laptop','desktop','monitor','phone','tablet','other')),
    manufacturer  TEXT NOT NULL,
    model         TEXT NOT NULL,
    os            TEXT NOT NULL DEFAULT '',
    purchase_date TEXT NOT NULL,
    warranty_end  TEXT NOT NULL,
    cost          REAL NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'in-stock' CHECK (status IN ('in-stock','assigned','repair','retired')),
    notes         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   INTEGER NOT NULL REFERENCES devices(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    assigned_at TEXT NOT NULL,
    returned_at TEXT,
    notes       TEXT NOT NULL DEFAULT ''
);
-- At most one open assignment per device.
CREATE UNIQUE INDEX IF NOT EXISTS ux_open_assignment ON assignments(device_id) WHERE returned_at IS NULL;

CREATE TABLE IF NOT EXISTS licenses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    software     TEXT NOT NULL,
    vendor       TEXT NOT NULL,
    license_type TEXT NOT NULL DEFAULT 'subscription',
    seats_total  INTEGER NOT NULL CHECK (seats_total >= 0),
    cost_per_seat REAL NOT NULL DEFAULT 0,
    expiry_date  TEXT,
    UNIQUE (software, vendor)
);

CREATE TABLE IF NOT EXISTS license_seats (
    license_id  INTEGER NOT NULL REFERENCES licenses(id) ON DELETE CASCADE,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    assigned_at TEXT NOT NULL,
    PRIMARY KEY (license_id, employee_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    at      TEXT NOT NULL,
    action  TEXT NOT NULL,
    detail  TEXT NOT NULL
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
