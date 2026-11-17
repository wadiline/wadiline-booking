from datetime import datetime

import pytest

from wadiline import db, holds, payments, seats, sunbula

STARTER_NAMES = frozenset({
    "re", "sqlite3", "dataclass", "datetime", "from_db_time", "Leg", "WadilineError",
    "KEY_PATTERN", "Payment", "PaymentError", "HoldEnded", "KeyReused", "PaymentInProgress",
    "payment_from_row", "find_payment", "HoldRecord", "hold_by_id",
})
# Added, removed or renamed module names start these tests. Comment edits leave them skipped.
if {name for name in vars(payments) if not name.startswith("__")} == STARTER_NAMES:
    pytest.skip("Payments are not written yet.", allow_module_level=True)

HOLDER = "app-7f3a"
NAME = "Ferial Gabr"
EMAIL = "ferial.gabr@inbox.example"
BOOKING = "WL-58264"


@pytest.fixture
def sim(clock):
    return sunbula.Simulator(clock)


@pytest.fixture
def trip(conn):
    return db.get_trip(conn, "ASW-0700")


def place(conn, trip, clock, seat=45, holder=HOLDER):
    with conn:
        return holds.place_hold(conn, trip, seat, trip.leg("Luxor", "Aswan"), holder, clock.now())


@pytest.fixture
def hold(conn, trip, clock):
    return place(conn, trip, clock)


@pytest.fixture
def confirm(conn, sim, hold, clock):
    def call(*, hold_id=hold.id, holder=HOLDER, card="tok_paid", key="k-1",
             name=NAME, kind="adult", email=EMAIL, now=None):
        with conn:
            return payments.confirm_booking(
                conn, sim, hold_id, holder, card, key, name, kind, email,
                clock.now() if now is None else now,
            )

    return call


def highest_booking(conn):
    return conn.execute("SELECT max(ref) FROM bookings").fetchone()[0]


def assert_no_payment(conn, sim):
    assert sim.charges() == []
    assert conn.execute("SELECT count(*) FROM payments").fetchone()[0] == 0


def test_paid_books(conn, trip, clock, confirm):
    payment = confirm()
    assert payment == payments.Payment(
        id=1, key="k-1", hold_id=1, amount_piastres=24000, charge_id="ch_000001",
        status="succeeded", booking_ref=BOOKING, refunded_piastres=0, passenger_name=NAME,
        passenger_type="adult", email=EMAIL, created_at=clock.now(), updated_at=clock.now(),
    )
    assert payments.find_payment(conn, "k-1") == payment
    booking = db.get_booking(conn, BOOKING)
    assert (booking.channel, booking.email, booking.sold_at) == ("app", EMAIL, clock.now())
    ticket, = booking.tickets
    assert (ticket.status, ticket.seat, ticket.leg) == ("sold", 45, trip.leg("Luxor", "Aswan"))
    assert (ticket.passenger_name, ticket.passenger_type, ticket.price_piastres) == (NAME, "adult", 24000)


def test_hold_ends_when_sold(conn, trip, clock, confirm):
    confirm()
    assert holds.active_holds(conn, trip, clock.now()) == []
    assert not seats.seat_is_free(trip, db.live_tickets(conn, trip), 45, trip.leg("Luxor", "Aswan"))


@pytest.mark.parametrize(("kind", "amount"), [("adult", 24000), ("child", 12000), ("student", 18000)],
                         ids=["adult", "child", "student"])
def test_price_by_type(conn, sim, confirm, kind, amount):
    payment = confirm(kind=kind)
    ticket, = db.get_booking(conn, payment.booking_ref).tickets
    charge, = sim.charges()
    assert charge.amount_piastres == payment.amount_piastres == ticket.price_piastres == amount


def test_repeat_same_booking(conn, sim, confirm):
    first = confirm()
    assert first.booking_ref == BOOKING
    assert confirm() == first
    assert len(sim.charges()) == 1 and highest_booking(conn) == BOOKING


def test_repeat_after_ten_minutes(sim, clock, confirm):
    first = confirm()
    clock.advance(minutes=11)
    assert confirm().booking_ref == first.booking_ref == BOOKING
    assert len(sim.charges()) == 1


def test_key_goes_to_sunbula(sim, confirm):
    confirm()
    charge, = sim.charges()
    assert charge.key == "k-1"


def test_declined(conn, trip, hold, clock, confirm):
    last_booking = highest_booking(conn)
    payment = confirm(card="tok_declined")
    assert payment.status == "declined" and payment.booking_ref is None
    assert holds.active_holds(conn, trip, clock.now()) == [hold]
    assert highest_booking(conn) == last_booking


def test_new_key_after_decline(conn, sim, confirm):
    assert confirm(card="tok_declined").status == "declined"
    payment = confirm(key="k-2")
    assert payment.booking_ref == BOOKING
    assert len(sim.charges()) == 2
    assert conn.execute("SELECT count(*) FROM payments").fetchone()[0] == 2


def test_declined_repeat(sim, confirm):
    first = confirm(card="tok_declined")
    assert first.status == "declined"
    assert confirm(card="tok_declined") == first
    assert len(sim.charges()) == 1


def test_pending_then_books(conn, trip, hold, sim, clock, confirm):
    first = confirm(card="tok_code_2")
    assert first.status == "pending" and first.booking_ref is None
    assert holds.active_holds(conn, trip, clock.now()) == [hold]
    clock.advance(minutes=2)
    current = confirm(card="tok_code_2")
    assert current.id == first.id
    assert current.status == "succeeded" and current.booking_ref == BOOKING
    assert current.updated_at == clock.now() and len(sim.charges()) == 1


def test_repeat_keeps_first_request(conn, sim, clock, confirm):
    first = confirm(card="tok_code_2", kind="child")
    assert first.status == "pending" and first.amount_piastres == 12000
    clock.advance(minutes=2)
    payment = confirm(card="tok_code_2", name="Moataz Nasr", kind="adult", email=None)
    booking = db.get_booking(conn, payment.booking_ref)
    ticket, = booking.tickets
    assert (ticket.passenger_name, ticket.passenger_type, ticket.price_piastres, booking.email) == (
        NAME, "child", 12000, EMAIL,
    )
    charge, = sim.charges()
    assert charge.amount_piastres == payment.amount_piastres == 12000


def test_still_pending(sim, clock, confirm):
    first = confirm(card="tok_code_5")
    clock.advance(minutes=1)
    payment = confirm(card="tok_code_5")
    assert payment.id == first.id
    assert payment.status == "pending" and payment.booking_ref is None
    assert len(sim.charges()) == 1


def test_pending_blocks_another_key(sim, confirm):
    assert confirm(card="tok_code_5").status == "pending"
    with pytest.raises(payments.PaymentInProgress):
        confirm(key="k-2")
    assert len(sim.charges()) == 1


def test_bank_code_never(sim, clock, confirm):
    first = confirm(card="tok_code_never")
    assert first.status == "pending"
    clock.advance(minutes=15)
    payment = confirm(card="tok_code_never")
    assert payment.id == first.id
    assert payment.status == "failed" and payment.booking_ref is None
    assert payment.refunded_piastres == 0 and sim.refunds() == []
    assert len(sim.charges()) == 1


def test_ended_before_charge(conn, sim, clock, confirm):
    clock.advance(minutes=10)
    with pytest.raises(payments.HoldEnded):
        confirm()
    assert_no_payment(conn, sim)


def test_active_just_before_end(clock, confirm):
    clock.advance(minutes=9, seconds=59)
    payment = confirm()
    assert payment.status == "succeeded" and payment.booking_ref == BOOKING


def test_released_before_charge(conn, hold, sim, clock, confirm):
    with conn:
        holds.release_hold(conn, hold.id, hold.holder, clock.now())
    with pytest.raises(payments.HoldEnded):
        confirm()
    assert sim.charges() == []


def test_sold_hold_takes_no_new_key(sim, confirm):
    assert confirm().booking_ref == BOOKING
    with pytest.raises(payments.HoldEnded):
        confirm(key="k-2")
    assert len(sim.charges()) == 1


def test_wrong_holder(sim, confirm):
    with pytest.raises(holds.HoldNotFound):
        confirm(holder="app-else")
    assert sim.charges() == []


def test_unknown_hold(confirm):
    with pytest.raises(holds.HoldNotFound):
        confirm(hold_id=99)


def test_key_reused(conn, trip, sim, clock, confirm):
    assert confirm().booking_ref == BOOKING
    second = place(conn, trip, clock, seat=46, holder="app-b2c4")
    with pytest.raises(payments.KeyReused):
        confirm(hold_id=second.id, holder=second.holder)
    assert len(sim.charges()) == 1


@pytest.mark.parametrize("key", ["", "k" * 65, "k 1"], ids=["empty", "long", "space"])
def test_bad_key(conn, sim, confirm, key):
    with pytest.raises(ValueError):
        confirm(key=key)
    assert_no_payment(conn, sim)


def test_unknown_card(conn, sim, confirm):
    with pytest.raises(ValueError):
        confirm(card="tok_other")
    assert_no_payment(conn, sim)


def test_bad_passenger_type(conn, sim, confirm):
    with pytest.raises(ValueError):
        confirm(kind="senior")
    assert_no_payment(conn, sim)


def test_naive_now(sim, confirm):
    with pytest.raises(ValueError):
        confirm(now=datetime(2026, 11, 11, 10))
    assert sim.charges() == []


def test_stored_text(conn, confirm):
    payment = confirm()
    row = conn.execute("SELECT created_at, updated_at, status FROM payments WHERE id = ?", (payment.id,)).fetchone()
    assert tuple(row) == ("2026-11-11T10:00:00Z", "2026-11-11T10:00:00Z", "succeeded")
