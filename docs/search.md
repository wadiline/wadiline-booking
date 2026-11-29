# Search for seats (BK-68)

`GET /search` takes three required query values, `from`, `to` and `date`.
Use a station name or code for each stop and a calendar date in ISO format.
Missing inputs, an invalid date, blank stops and a search from a stop to itself
give 422 with code `bad_request`. A valid search without trips returns an empty list.

A row has `trip`, `date`, `departs_at` and `arrives_at` at the requested stops
in Cairo time with offsets. It also has `seats_left` and `fares_piastres`, an
object with the fare for `adult`, `child` and `student`. Return rows in timetable
order and keep full trips in the result with zero seats left.

Count each seat once if a sold ticket or an active hold overlaps the leg.
Cancelled tickets and released holds free the seat. A hold expires at its stated
time. When two legs only meet at a stop they can share a seat. Search includes
holds for every holder. It gives the count when it runs. Placing a hold is the
separate step that reserves a seat.

Use the request clock and the existing timetable, seat, hold and fare rules.
Search reads the database. It makes no bookings and changes no holds.
