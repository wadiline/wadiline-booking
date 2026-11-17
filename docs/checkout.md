# Checkout in the app (BK-63)

1. The passenger picks a seat, and the app places a hold: `POST /trips/{trip_code}/holds`,
   in `docs/api.md` under "Holds".
2. The passenger enters their card on Sunbula's screen, and the app gets a card token.
3. The app confirms the hold: `POST /holds/{hold_id}/confirm`. We charge the card through
   Sunbula and sell the ticket if the charge has succeeded and the hold is still active
   when the app confirms.

## POST /holds/{hold_id}/confirm

The header `Idempotency-Key` holds 1 to 64 letters, digits, `-` or `_`. Make one key when a
passenger starts a payment. Keep it if they tap twice, the network drops or the bank is still
deciding. A retry gives the current result for the original passenger and fare. Make a new
key only for a new attempt after a final failure.

    {"holder": "app-7f3a", "card": "tok_paid",
     "passenger": {"name": "Ferial Gabr", "type": "adult"}, "email": "ferial.gabr@inbox.example"}

`holder` is the one the hold was placed for, 1 to 64 characters, and `card` is the token from
Sunbula's screen. `email` may be left out or null. The price is the fare for the hold's leg and
the passenger's type (`docs/rules/fares.md`), and the ticket is sold on the `app` channel.

| Status | Code | When |
| --- | --- | --- |
| 201 | | The charge succeeded and the ticket is sold. The body is the booking. |
| 200 | | A repeat of a confirm that sold a ticket. The same body. |
| 202 | | The charge is pending. Send the same request again in a few seconds. |
| 402 | `payment_declined` | The card was declined, or the bank code never came. Nothing is taken. The hold stays until it ends; another card needs a new key. |
| 404 | `hold_not_found` | No such hold, or it belongs to someone else. |
| 409 | `hold_ended` | The hold has ended or been released, so nothing is sold on it. |
| 409 | `key_reused` | The key was used for another hold. |
| 409 | `payment_pending` | Another try on this hold is still pending. |
| 422 | `bad_request` | A missing or malformed key, a holder outside 1 to 64 characters, an unknown card on a new charge, or a body that does not fit. |

The body of a 201 or 200:

    {"ref": "WL-58264", "hold_id": "H-000001", "trip": "ASW-0700", "date": "2026-11-11",
     "seat": 45, "from": "Luxor", "to": "Aswan",
     "passenger": {"name": "Ferial Gabr", "type": "adult"},
     "price_piastres": 24000, "price": "240 EGP"}

The body of a 202: `{"hold_id": "H-000001", "status": "pending"}`. Errors have the same shape as
every other error: `{"detail": {"code": ..., "message": ...}}`. A hold ID is written as it was
issued, `H-` and six or more digits; any other form gets 404 `hold_not_found`.

The route takes Sunbula from `sunbula.get_provider`, the same way the hold routes get their clock from
`get_clock`, so tests can give it a simulator.
