import re
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from wadiline import db, search, timetable
from wadiline.api import app
from wadiline.clock import to_db_time
from wadiline.models import Leg, PassengerType

if not any(isinstance(route, APIRoute) and "GET" in route.methods
           and "search" in re.sub(r"\{[^}]*\}", "", route.path).lower()
           for route in app.routes) and not any(not name.startswith("_") for name in vars(search)):
    pytest.skip("Search is not built yet.", allow_module_level=True)

CASES = Path(__file__).resolve().parents[1] / "data/search/leg-cases.json"
PARAMS = {"from": "AST", "to": "Aswan", "date": "2026-11-12"}


@pytest.fixture
def trip(conn):
    timetable.import_trips(conn, timetable.load_export(CASES))
    return db.get_trip(conn, "QA-EARLY", "2026-11-12")


def rows(client, **params):
    response = client.get("/search", params={**PARAMS, **params})
    assert response.status_code == 200
    return response.json()


def book(conn, trip, clock, seat, leg):
    with conn:
        return db.create_booking(conn, trip, seat, leg, "Sample", PassengerType.ADULT,
                                 "counter", None, clock.now())


def hold(conn, trip, clock, seat, leg, *, seconds=600, released=False):
    now = clock.now()
    with conn:
        conn.execute(
            "INSERT INTO holds (trip_id, seat, board, alight, holder, created_at, expires_at, "
            "released_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (trip.id, seat, leg.board, leg.alight, f"sample-{seat}", to_db_time(now),
             to_db_time(now + timedelta(seconds=seconds)), to_db_time(now) if released else None),
        )


def test_requested_leg_order_date_and_fares(client, trip, conn):
    results = rows(client)
    assert [row["trip"] for row in results] == ["QA-EARLY", "QA-LATE"]
    adult = db.fare_table(conn, trip.route_code)["AST", "ASW"]
    assert results[0] == {
        "trip": "QA-EARLY",
        "date": "2026-11-12",
        "departs_at": "2026-11-12T12:30:00+02:00",
        "arrives_at": "2026-11-12T19:50:00+02:00",
        "seats_left": 4,
        "fares_piastres": {"adult": adult, "child": adult // 2, "student": adult * 3 // 4},
    }
    assert [r["trip"] for r in rows(client, date="2026-11-13")] == ["QA-TOMORROW"]


def test_requested_leg_and_distinct_seats(client, trip, conn, clock):
    book(conn, trip, clock, 1, Leg(0, 1))
    book(conn, trip, clock, 2, Leg(0, 2))
    hold(conn, trip, clock, 2, Leg(2, 3))
    hold(conn, trip, clock, 3, Leg(1, 3))
    assert [r["seats_left"] for r in rows(client)] == [2, 4]


def test_expired_released_and_cancelled(client, trip, conn, clock):
    booking = book(conn, trip, clock, 1, Leg(1, 3))
    with conn:
        db.cancel_booking(conn, booking.ref, clock.now())
    hold(conn, trip, clock, 2, Leg(1, 3), seconds=0)
    hold(conn, trip, clock, 3, Leg(1, 3), released=True)
    hold(conn, trip, clock, 4, Leg(1, 3), seconds=1)
    assert rows(client)[0]["seats_left"] == 3
    clock.advance(seconds=1)
    assert rows(client)[0]["seats_left"] == 4


def test_sold_out_remains_visible(client, trip, conn, clock):
    for seat in range(1, 5):
        book(conn, trip, clock, seat, Leg(1, 3))
    assert rows(client)[0]["seats_left"] == 0


@pytest.mark.parametrize("params", [
    {"from": "Aswan", "to": "Assiut"}, {"from": "Alexandria"}, {"date": "2026-11-14"},
])
def test_no_matching_trip(client, trip, params):
    assert rows(client, **params) == []


@pytest.mark.parametrize("params", [
    {"from": "AST", "to": "Aswan"}, {**PARAMS, "date": "not-a-date"},
    {**PARAMS, "date": "2026-02-30"}, {**PARAMS, "from": "  "},
    {**PARAMS, "to": "Assiut"},
])
def test_bad_query(client, params):
    response = client.get("/search", params=params)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "bad_request"
