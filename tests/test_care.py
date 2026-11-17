import sqlite3
from datetime import timedelta

import pytest

from wadiline import care

BOOKING = "WL-58117"


def test_open_case_fields(conn, clock):
    with conn:
        case = care.open_case(conn, "Contact the passenger.", clock.now(), booking_ref=BOOKING)
    assert case == care.CareCase(
        id=1, reason="Contact the passenger.", booking_ref=BOOKING, payment_id=None,
        opened_at=clock.now(), closed_at=None,
    )


def test_stored_utc(conn, clock):
    with conn:
        case = care.open_case(conn, "Check the booking.", clock.now(), booking_ref=BOOKING)
    row = conn.execute("SELECT opened_at FROM care_cases WHERE id = ?", (case.id,)).fetchone()
    assert row["opened_at"] == "2026-11-11T10:00:00Z"


def test_open_cases_order(conn, clock):
    now = clock.now()
    with conn:
        later = care.open_case(conn, "Later request.", now + timedelta(minutes=5), booking_ref=BOOKING)
        earlier = care.open_case(conn, "Earlier request.", now, booking_ref=BOOKING)
        closed = care.open_case(conn, "Resolved request.", now, booking_ref=BOOKING)
        conn.execute("UPDATE care_cases SET closed_at = opened_at WHERE id = ?", (closed.id,))
    assert care.open_cases(conn) == [earlier, later]


def test_reason_200_characters(conn, clock):
    reason = "x" * 200
    with conn:
        case = care.open_case(conn, reason, clock.now(), booking_ref=BOOKING)
    assert case.reason == reason


@pytest.mark.parametrize(("reason", "booking_ref", "naive"), [
    ("", BOOKING, False), ("x" * 201, BOOKING, False),
    ("Contact the passenger.", None, False), ("Contact the passenger.", BOOKING, True),
], ids=["empty-reason", "long-reason", "no-subject", "naive-now"])
def test_refused(conn, clock, reason, booking_ref, naive):
    now = clock.now().replace(tzinfo=None) if naive else clock.now()
    with pytest.raises(ValueError), conn:
        care.open_case(conn, reason, now, booking_ref=booking_ref)
    assert care.open_cases(conn) == []


def test_unknown_booking(conn, clock):
    with pytest.raises(sqlite3.IntegrityError), conn:
        care.open_case(conn, "Check the booking.", clock.now(), booking_ref="WL-99999")
