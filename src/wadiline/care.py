"""Customer care's queue (BK-66). Amira's team works through open cases every hour.

A case asks a person to contact a passenger about something the booking system could not
finish by itself. Their tool reads the care_cases table; this module writes to it.
"""
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from wadiline.clock import from_db_time, to_db_time

REASON_MAX = 200


@dataclass(frozen=True, slots=True)
class CareCase:
    id: int
    reason: str
    booking_ref: str | None
    payment_id: int | None
    opened_at: datetime
    closed_at: datetime | None


def case_from_row(row: sqlite3.Row) -> CareCase:
    closed = row["closed_at"]
    return CareCase(row["id"], row["reason"], row["booking_ref"], row["payment_id"],
                    from_db_time(row["opened_at"]), from_db_time(closed) if closed else None)


def open_case(conn, reason: str, now: datetime, *, booking_ref: str | None = None,
              payment_id: int | None = None) -> CareCase:
    if not isinstance(reason, str) or not 1 <= len(reason) <= REASON_MAX:
        raise ValueError("A reason must be 1 to 200 characters.")
    if booking_ref is None and payment_id is None:
        raise ValueError("A care case needs a booking or payment.")
    row = conn.execute(
        "INSERT INTO care_cases (reason, booking_ref, payment_id, opened_at) VALUES (?, ?, ?, ?) RETURNING *",
        (reason, booking_ref, payment_id, to_db_time(now)),
    ).fetchone()
    return case_from_row(row)


def open_cases(conn) -> list[CareCase]:
    return [case_from_row(row) for row in conn.execute(
        "SELECT * FROM care_cases WHERE closed_at IS NULL ORDER BY opened_at, id")]
