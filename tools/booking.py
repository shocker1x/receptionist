"""Booking logic, independent of LiveKit so evals can check DB state directly.

Every function returns a plain dict. The agent turns it into a short spoken reply.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from .clinic import HOURS, SLOT_MINUTES
from .db import normalize_phone


class BookingError(ValueError):
    """A problem the caller can fix (bad time, slot taken, unknown booking)."""


def _parse_start(start: str) -> datetime:
    try:
        dt = datetime.fromisoformat(start.strip())
    except ValueError as e:
        raise BookingError(f"could not read the time {start!r}; use YYYY-MM-DDTHH:MM") from e
    return dt.replace(second=0, microsecond=0, tzinfo=None)


def _day_slots(day: date) -> list[datetime]:
    if day.weekday() not in HOURS:
        return []
    open_h, close_h = HOURS[day.weekday()]
    t = datetime.combine(day, datetime.min.time()).replace(hour=open_h)
    end = t.replace(hour=close_h)
    slots = []
    while t + timedelta(minutes=SLOT_MINUTES) <= end:
        slots.append(t)
        t += timedelta(minutes=SLOT_MINUTES)
    return slots


def _taken(conn: sqlite3.Connection, day: date, exclude_id: int | None = None) -> set[str]:
    rows = conn.execute(
        "SELECT id, start FROM appointments WHERE status='booked' AND start LIKE ?",
        (day.isoformat() + "%",),
    ).fetchall()
    return {r["start"] for r in rows if r["id"] != exclude_id}


def _validate_slot(
    conn: sqlite3.Connection, dt: datetime, now: datetime, exclude_id: int | None = None
) -> None:
    if dt <= now:
        raise BookingError("that time is in the past")
    if dt not in _day_slots(dt.date()):
        raise BookingError("the clinic is closed then, or that is not a half-hour slot")
    if dt.isoformat(timespec="minutes") in _taken(conn, dt.date(), exclude_id):
        raise BookingError("that slot is already taken")


def check_availability(conn: sqlite3.Connection, day: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    try:
        d = date.fromisoformat(day.strip()[:10])
    except ValueError as e:
        raise BookingError(f"could not read the date {day!r}; use YYYY-MM-DD") from e
    taken = _taken(conn, d)
    free = [
        s.strftime("%H:%M")
        for s in _day_slots(d)
        if s > now and s.isoformat(timespec="minutes") not in taken
    ]
    return {"date": d.isoformat(), "weekday": d.strftime("%A"), "open": d.weekday() in HOURS, "free_slots": free}


def _upsert_customer(conn: sqlite3.Connection, name: str, phone: str) -> int:
    p = normalize_phone(phone)
    if len(p) < 7:
        raise BookingError("that phone number looks too short")
    row = conn.execute("SELECT id FROM customers WHERE phone=?", (p,)).fetchone()
    if row:
        if name.strip():
            conn.execute("UPDATE customers SET name=? WHERE id=?", (name.strip(), row["id"]))
        return row["id"]
    return conn.execute(
        "INSERT INTO customers(name, phone) VALUES (?, ?)", (name.strip() or "Unknown", p)
    ).lastrowid


def book(conn: sqlite3.Connection, name: str, phone: str, start: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    dt = _parse_start(start)
    with conn:
        _validate_slot(conn, dt, now)
        cid = _upsert_customer(conn, name, phone)
        end = dt + timedelta(minutes=SLOT_MINUTES)
        aid = conn.execute(
            "INSERT INTO appointments(customer_id, start, end) VALUES (?, ?, ?)",
            (cid, dt.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")),
        ).lastrowid
    return {"appointment_id": aid, "name": name.strip(), "start": dt.isoformat(timespec="minutes")}


def find_booking_by_phone(conn: sqlite3.Connection, phone: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    rows = conn.execute(
        """SELECT a.id, a.start, c.name FROM appointments a JOIN customers c ON c.id = a.customer_id
           WHERE c.phone=? AND a.status='booked' AND a.start >= ? ORDER BY a.start""",
        (normalize_phone(phone), now.isoformat(timespec="minutes")),
    ).fetchall()
    return {"appointments": [dict(r) for r in rows]}


def _get_booked(conn: sqlite3.Connection, appointment_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM appointments WHERE id=? AND status='booked'", (appointment_id,)
    ).fetchone()
    if not row:
        raise BookingError(f"no active appointment with id {appointment_id}")
    return row


def reschedule(conn: sqlite3.Connection, appointment_id: int, new_start: str, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    dt = _parse_start(new_start)
    with conn:
        old = _get_booked(conn, appointment_id)
        _validate_slot(conn, dt, now, exclude_id=appointment_id)
        end = dt + timedelta(minutes=SLOT_MINUTES)
        conn.execute(
            "UPDATE appointments SET start=?, end=? WHERE id=?",
            (dt.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"), appointment_id),
        )
    return {"appointment_id": appointment_id, "old_start": old["start"], "new_start": dt.isoformat(timespec="minutes")}


def cancel(conn: sqlite3.Connection, appointment_id: int) -> dict:
    with conn:
        old = _get_booked(conn, appointment_id)
        conn.execute("UPDATE appointments SET status='cancelled' WHERE id=?", (appointment_id,))
    return {"appointment_id": appointment_id, "cancelled_start": old["start"]}
