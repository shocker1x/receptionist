"""SQLite store for customers and appointments.

Times are naive local clinic time stored as ISO strings ("2026-12-15T14:30").
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "clinic.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS appointments (
    id          INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    start       TEXT NOT NULL,
    end         TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'cancelled')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_appt_start ON appointments(start, status);
"""


def db_path() -> Path:
    return Path(os.getenv("CLINIC_DB", DEFAULT_DB))


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path) if path else db_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def normalize_phone(phone: str) -> str:
    """Keep digits only, so "98765 43210" and "+91-98765-43210" match on the last 10 digits."""
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) > 10 else digits
