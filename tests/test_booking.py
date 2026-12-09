from datetime import datetime

import pytest

from tools import booking, db

NOW = datetime(2026, 12, 14, 8, 0)  # a Monday morning


@pytest.fixture
def conn():
    return db.connect(":memory:")


def test_availability_and_book(conn):
    free = booking.check_availability(conn, "2026-12-15", now=NOW)["free_slots"]
    assert free[0] == "09:00" and free[-1] == "16:30" and len(free) == 16
    r = booking.book(conn, "Asha Rao", "+91 98765-43210", "2026-12-15T09:00", now=NOW)
    assert r["appointment_id"] == 1
    assert "09:00" not in booking.check_availability(conn, "2026-12-15", now=NOW)["free_slots"]
    with pytest.raises(booking.BookingError, match="taken"):
        booking.book(conn, "Someone", "1112223333", "2026-12-15T09:00", now=NOW)


def test_closed_and_past(conn):
    assert booking.check_availability(conn, "2026-12-20", now=NOW)["free_slots"] == []  # Sunday
    with pytest.raises(booking.BookingError, match="closed"):
        booking.book(conn, "A", "9876543210", "2026-12-19T14:00", now=NOW)  # Saturday afternoon
    with pytest.raises(booking.BookingError, match="past"):
        booking.book(conn, "A", "9876543210", "2026-12-01T10:00", now=NOW)


def test_lookup_reschedule_cancel(conn):
    booking.book(conn, "Asha", "9876543210", "2026-12-15T10:00", now=NOW)
    found = booking.find_booking_by_phone(conn, "+91 98765 43210", now=NOW)["appointments"]
    assert [a["start"] for a in found] == ["2026-12-15T10:00"]
    aid = found[0]["id"]
    booking.reschedule(conn, aid, "2026-12-17T18:30", now=NOW)  # Thursday late hours
    assert booking.find_booking_by_phone(conn, "9876543210", now=NOW)["appointments"][0]["start"] == "2026-12-17T18:30"
    booking.cancel(conn, aid)
    assert booking.find_booking_by_phone(conn, "9876543210", now=NOW)["appointments"] == []
    with pytest.raises(booking.BookingError):
        booking.cancel(conn, aid)
