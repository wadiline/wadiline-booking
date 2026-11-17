# Sunbula card payments

Sunbula takes card payments for the app. The passenger enters their card on Sunbula's own
screen, and the app sends us a card token, never the card number. We charge the token through
Sunbula's card API, version 1. Wadiline's servers use the live client. This repository has
`src/wadiline/sunbula.py`, an offline simulator that answers the same way.

## Charges

`charge(card, amount_piastres, key)` asks Sunbula to take the amount from the card. It answers
with the charge. Its `status` is one of:

- `succeeded`: the money is taken.
- `declined`: the bank said no. Nothing is taken.
- `pending`: the bank has asked the passenger for a code. Sunbula waits up to 15 minutes for it.
  The charge then succeeds, or fails if no code comes.
- `failed`: no code came. Nothing is taken.

`get_charge(charge_id)` gives a charge as it stands now. A pending charge keeps its ID when it
succeeds or fails.

## Keys

Every charge carries a key of 1 to 64 letters, digits, `-` or `_`. Sunbula remembers it. A charge
with a key Sunbula has seen, for the same card and amount, gets the first charge back and takes no
more money. The same key with another card or amount is refused.

## Refunds

`refund(charge_id, amount_piastres, key)` gives back part or all of a charge that succeeded.
Refund keys are kept apart from charge keys. Repeat the same refund with its original key to
get the first refund back. Sunbula refuses that key for a different charge or amount.

## Test cards

The simulator knows these tokens and refuses any other.

| Token | What happens |
| --- | --- |
| `tok_paid` | succeeds at once |
| `tok_declined` | declined at once |
| `tok_code_1` to `tok_code_15` | pending, then succeeds that many minutes after the charge |
| `tok_code_never` | pending, then fails 15 minutes after the charge |

The simulator takes the time from its clock, so tests move it with the `clock` fixture.
The simulator keeps its charges in memory and starts again at `ch_000001` after an API restart,
so a saved ID can name a different charge. After restarting the API, run `python -m wadiline seed --force`
to reset the local sample before trying payments again.
