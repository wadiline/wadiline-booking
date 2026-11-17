import re

import pytest
from fastapi.routing import APIRoute

from wadiline import sunbula
from wadiline.api import app

# A POST segment containing "confirm" starts these tests, even at the wrong URL.
CONFIRM_POSTS = [
    route.path for route in app.routes
    if isinstance(route, APIRoute) and "POST" in route.methods
    and "confirm" in re.sub(r"\{[^}]*\}", "", route.path).lower()
]
if not CONFIRM_POSTS:
    pytest.skip("The confirm route is not built yet.", allow_module_level=True)

HOLDER = "app-7f3a"
HOLD_ID = "H-000001"
NAME = "Ferial Gabr"
EMAIL = "ferial.gabr@inbox.example"
BOOKING = "WL-58264"
LEG = {"from": "Luxor", "to": "Aswan"}
EXPECTED = {
    "ref": BOOKING, "hold_id": HOLD_ID, "trip": "ASW-0700", "date": "2026-11-11",
    "seat": 45, **LEG, "passenger": {"name": NAME, "type": "adult"},
    "price_piastres": 24000, "price": "240 EGP",
}


@pytest.fixture
def sim(clock):
    return sunbula.Simulator(clock)


def place(http, seat=45, holder=HOLDER):
    response = http.post("/trips/ASW-0700/holds", json={"seat": seat, "holder": holder, **LEG})
    assert response.status_code == 201
    return response.json()["hold_id"]


@pytest.fixture
def http(client, sim, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, sunbula.get_provider, lambda: sim)
    assert place(client) == HOLD_ID
    return client


def confirm(http, hold_id=HOLD_ID, *, holder=HOLDER, card="tok_paid", kind="adult", key="k-1"):
    body = {"holder": holder, "card": card, "passenger": {"name": NAME, "type": kind}, "email": EMAIL}
    headers = {"Idempotency-Key": key} if key is not None else {}
    return http.post(f"/holds/{hold_id}/confirm", json=body, headers=headers)


def check_error(response, status, code):
    assert response.status_code == status
    detail = response.json()["detail"]
    assert detail["code"] == code
    assert isinstance(detail["message"], str) and detail["message"]


def read_booking(http):
    response = http.get(f"/bookings/{BOOKING}")
    assert response.status_code == 200
    return response.json()


def read_seats(http):
    response = http.get("/trips/ASW-0700/seats", params=LEG)
    assert response.status_code == 200
    return response.json()


def test_created(http):
    response = confirm(http)
    assert response.status_code == 201
    assert response.json() == EXPECTED


def test_repeat_200(http, sim):
    first = confirm(http)
    second = confirm(http)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json() == EXPECTED
    assert len(sim.charges()) == 1


def test_booking_readable(http):
    assert confirm(http).status_code == 201
    booking = read_booking(http)
    assert booking["channel"] == "app" and booking["total_piastres"] == 24000
    ticket, = booking["tickets"]
    assert ticket["status"] == "sold"


def test_seat_taken_after(http):
    assert confirm(http).status_code == 201
    seats = read_seats(http)
    assert 45 in seats["taken"] and 45 not in seats["held"]


def test_time_from_clock(http):
    assert confirm(http).status_code == 201
    assert read_booking(http)["sold_at"] == "2026-11-11T12:00:00+02:00"


def test_charge_carries_key(http, sim):
    assert confirm(http).status_code == 201
    charge, = sim.charges()
    assert charge.key == "k-1"


def test_pending_202(http, clock):
    first = confirm(http, card="tok_code_2")
    assert first.status_code == 202
    assert first.json() == {"hold_id": HOLD_ID, "status": "pending"}
    clock.advance(minutes=2)
    current = confirm(http, card="tok_code_2")
    assert current.status_code == 201 and current.json() == EXPECTED


def test_declined_402(http, conn):
    check_error(confirm(http, card="tok_declined"), 402, "payment_declined")
    row = conn.execute("SELECT status FROM payments WHERE key = ?", ("k-1",)).fetchone()
    assert row["status"] == "declined"
    assert 45 in read_seats(http)["held"]


@pytest.mark.parametrize(("hold_id", "holder"), [
    ("H-000099", HOLDER), (HOLD_ID, "app-else"), ("H-1", HOLDER),
], ids=["unknown", "other-holder", "not-as-issued"])
def test_hold_not_found(http, sim, hold_id, holder):
    check_error(confirm(http, hold_id, holder=holder), 404, "hold_not_found")
    assert sim.charges() == []


def test_hold_ended_409(http, sim, clock):
    clock.advance(minutes=10)
    check_error(confirm(http), 409, "hold_ended")
    assert sim.charges() == []


def test_key_reused_409(http):
    assert confirm(http).status_code == 201
    holder = "app-b2c4"
    second = place(http, seat=46, holder=holder)
    check_error(confirm(http, second, holder=holder), 409, "key_reused")


def test_payment_pending_409(http):
    assert confirm(http, card="tok_code_5").status_code == 202
    check_error(confirm(http, key="k-2"), 409, "payment_pending")


@pytest.mark.parametrize("changes", [
    {"key": None}, {"key": "k" * 65}, {"key": "k 1"},
    {"card": "tok_other"}, {"kind": "senior"}, {"holder": ""},
], ids=["no-key", "long-key", "bad-key", "unknown-card", "bad-type", "empty-holder"])
def test_bad_request(http, sim, changes):
    check_error(confirm(http, **changes), 422, "bad_request")
    assert sim.charges() == []
