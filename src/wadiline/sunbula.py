"""Sunbula's card API, version 1, as an offline simulator (BK-65). How we use it is in docs/sunbula.md.

The live client runs on Wadiline's servers and is not in this repository. The simulator answers
as the live API does, from memory and with no network. Tests and local runs use it, and the API
takes it from get_provider.
"""
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from threading import Lock

from wadiline.clock import Clock, SystemClock, _require_aware

BANK_CODE_MINUTES = 15
_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CODE_CARD = re.compile(r"tok_code_([1-9]|1[0-5])")


@dataclass(frozen=True, slots=True)
class Charge:
    id: str
    card: str
    amount_piastres: int
    key: str
    status: str
    created_at: datetime
    decided_at: datetime | None
    refunded_piastres: int


@dataclass(frozen=True, slots=True)
class Refund:
    id: str
    charge_id: str
    amount_piastres: int
    key: str
    created_at: datetime


class SunbulaError(Exception):
    """Sunbula refused the request."""


class UnknownCard(SunbulaError, ValueError):
    """The card token is not one Sunbula issued."""


class KeyMismatch(SunbulaError):
    """The key was already used for another card, amount or charge."""


class UnknownCharge(SunbulaError, LookupError):
    """No charge has that ID."""


class RefundRefused(SunbulaError):
    """The charge has not succeeded, or the refund is more than is left."""


def _validate(amount: int, key: str) -> None:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("A key must be 1 to 64 letters, digits, '-' or '_'.")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
        raise ValueError("An amount must be a whole number of piastres above 0.")


class Simulator:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._lock = Lock()
        self._charges: dict[str, Charge] = {}
        self._charge_keys: dict[str, str] = {}
        self._refunds: dict[str, Refund] = {}

    def _now(self) -> datetime:
        now = self._clock.now()
        _require_aware(now)
        return now

    def _read(self, charge_id: str) -> Charge:
        try:
            charge = self._charges[charge_id]
        except KeyError:
            raise UnknownCharge(f"No charge has ID {charge_id}.") from None
        if charge.status == "pending":
            never = charge.card == "tok_code_never"
            minutes = BANK_CODE_MINUTES if never else int(charge.card.removeprefix("tok_code_"))
            end = charge.created_at + timedelta(minutes=minutes)
            if self._now() >= end:
                charge = replace(charge, status="failed" if never else "succeeded", decided_at=end)
                self._charges[charge_id] = charge
        return charge

    def charge(self, card: str, amount_piastres: int, key: str) -> Charge:
        _validate(amount_piastres, key)
        with self._lock:
            if key in self._charge_keys:
                charge_id = self._charge_keys[key]
                earlier = self._charges[charge_id]
                if (earlier.card, earlier.amount_piastres) != (card, amount_piastres):
                    raise KeyMismatch("The key was used for another card or amount.")
                return self._read(charge_id)
            if card == "tok_paid":
                status = "succeeded"
            elif card == "tok_declined":
                status = "declined"
            elif card == "tok_code_never" or isinstance(card, str) and _CODE_CARD.fullmatch(card):
                status = "pending"
            else:
                raise UnknownCard("The card token is not one Sunbula issued.")
            now = self._now()
            charge_id = f"ch_{len(self._charges) + 1:06d}"
            charge = Charge(charge_id, card, amount_piastres, key, status, now,
                            None if status == "pending" else now, 0)
            self._charges[charge_id] = charge
            self._charge_keys[key] = charge_id
            return charge

    def get_charge(self, charge_id: str) -> Charge:
        with self._lock:
            return self._read(charge_id)

    def refund(self, charge_id: str, amount_piastres: int, key: str) -> Refund:
        _validate(amount_piastres, key)
        with self._lock:
            if key in self._refunds:
                earlier = self._refunds[key]
                if (earlier.charge_id, earlier.amount_piastres) != (charge_id, amount_piastres):
                    raise KeyMismatch("The refund key was used for another charge or amount.")
                return earlier
            charge = self._read(charge_id)
            if charge.status != "succeeded" or amount_piastres > charge.amount_piastres - charge.refunded_piastres:
                raise RefundRefused("The charge has not succeeded, or the refund is more than is left.")
            refund = Refund(f"re_{len(self._refunds) + 1:06d}", charge_id, amount_piastres, key, self._now())
            self._refunds[key] = refund
            self._charges[charge_id] = replace(charge, refunded_piastres=charge.refunded_piastres + amount_piastres)
            return refund

    def charges(self) -> list[Charge]:
        with self._lock:
            return [self._read(charge_id) for charge_id in self._charges]

    def refunds(self) -> list[Refund]:
        with self._lock:
            return list(self._refunds.values())


_provider: Simulator | None = None
_provider_lock = Lock()


def get_provider() -> Simulator:
    global _provider
    with _provider_lock:
        if _provider is None:
            _provider = Simulator(SystemClock())
        return _provider
