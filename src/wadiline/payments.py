"""Card payments for the app's checkout (BK-65). The rules are in docs/rules/payments.md, and
how we use Sunbula is in docs/sunbula.md.

A payment is one attempt to pay for a hold. The app gives that attempt a key and reuses it
when it retries. The payments table saves Sunbula's charge ID, the last status Sunbula gave
for that charge and the passenger the booking is for.

Still to write:

    confirm_booking(conn, provider, hold_id, holder, card, key, passenger_name,
                    passenger_type, email, now) -> Payment
        Pays for an active hold through `provider` (Sunbula) and, once the charge has
        succeeded, sells the hold's seat and leg as a booking on the "app" channel and ends
        the hold. Returns the payment as saved.
        The first confirm with a key charges `card` with that key, for the fare of the
        hold's leg and the passenger's type, and saves one payment. A repeat with the same
        key charges nothing more: it returns the same payment, asks Sunbula again while the
        charge is pending, and sells the booking, for the passenger of the first confirm,
        once the charge has succeeded. Raises HoldNotFound (from holds) when there is no
        such hold or it belongs to someone else, KeyReused when the key was used for another
        hold, PaymentInProgress when another key's charge on the hold is still pending,
        HoldEnded when the hold has ended or been released before its card is charged, and
        ValueError for a key that is not 1 to 64 letters, digits, "-" or "_", an unknown
        card on a new charge, an unknown passenger type, or a naive `now`.
"""
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from wadiline.clock import from_db_time
from wadiline.models import Leg, WadilineError

KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True, slots=True)
class Payment:
    id: int
    key: str
    hold_id: int
    amount_piastres: int
    charge_id: str
    status: str
    booking_ref: str | None
    refunded_piastres: int
    passenger_name: str
    passenger_type: str
    email: str | None
    created_at: datetime
    updated_at: datetime


class PaymentError(WadilineError):
    """A payment could not be completed."""


class HoldEnded(PaymentError):
    """The hold has ended or was released, so nothing can be sold on it."""


class KeyReused(PaymentError):
    """The idempotency key was used for another hold."""


class PaymentInProgress(PaymentError):
    """Another try to pay for this hold is still pending."""


def payment_from_row(row: sqlite3.Row) -> Payment:
    return Payment(row["id"], row["key"], row["hold_id"], row["amount_piastres"], row["charge_id"],
                   row["status"], row["booking_ref"], row["refunded_piastres"], row["passenger_name"],
                   row["passenger_type"], row["email"], from_db_time(row["created_at"]),
                   from_db_time(row["updated_at"]))


def find_payment(conn, key: str) -> Payment | None:
    """The payment saved under this key, or None. It only reads."""
    row = conn.execute("SELECT * FROM payments WHERE key = ?", (key,)).fetchone()
    return payment_from_row(row) if row else None


@dataclass(frozen=True, slots=True)
class HoldRecord:
    """A hold as payments reads it from the holds table, whether or not it has ended."""
    id: int
    trip_id: int
    seat: int
    leg: Leg
    holder: str
    expires_at: datetime
    released_at: datetime | None

    @property
    def ref(self) -> str:
        return f"H-{self.id:06d}"


def hold_by_id(conn, hold_id: int) -> HoldRecord | None:
    """The hold with this ID, whether or not it has ended, or None. It only reads."""
    row = conn.execute("SELECT * FROM holds WHERE id = ?", (hold_id,)).fetchone()
    if row is None:
        return None
    released = row["released_at"]
    return HoldRecord(row["id"], row["trip_id"], row["seat"], Leg(row["board"], row["alight"]),
                      row["holder"], from_db_time(row["expires_at"]),
                      from_db_time(released) if released else None)
