from datetime import timedelta

import pytest

from wadiline import sunbula


@pytest.fixture
def sim(clock):
    return sunbula.Simulator(clock)


def test_paid_charge(sim, clock):
    assert sim.charge("tok_paid", 24000, "k-1") == sunbula.Charge(
        id="ch_000001", card="tok_paid", amount_piastres=24000, key="k-1", status="succeeded",
        created_at=clock.now(), decided_at=clock.now(), refunded_piastres=0,
    )


def test_declined_charge(sim, clock):
    charge = sim.charge("tok_declined", 24000, "k-1")
    assert charge.status == "declined"
    assert charge.decided_at == charge.created_at == clock.now()
    assert charge.refunded_piastres == 0


def test_ids_count_up(sim):
    first = sim.charge("tok_paid", 24000, "k-1")
    second = sim.charge("tok_paid", 24000, "k-2")
    assert (first.id, second.id) == ("ch_000001", "ch_000002")


def test_same_key_same_charge(sim):
    first = sim.charge("tok_paid", 24000, "k-1")
    assert sim.charge("tok_paid", 24000, "k-1") == first
    assert sim.charges() == [first]


@pytest.mark.parametrize(("card", "amount"), [("tok_declined", 24000), ("tok_paid", 12000)],
                         ids=["card", "amount"])
def test_key_mismatch(sim, card, amount):
    first = sim.charge("tok_paid", 24000, "k-1")
    with pytest.raises(sunbula.KeyMismatch):
        sim.charge(card, amount, "k-1")
    assert sim.charges() == [first]


def test_bank_code_succeeds(sim, clock):
    first = sim.charge("tok_code_3", 24000, "k-1")
    assert first.status == "pending" and first.decided_at is None
    clock.advance(minutes=2, seconds=59)
    assert sim.get_charge(first.id) == first
    clock.advance(seconds=1)
    current = sim.charge("tok_code_3", 24000, "k-1")
    assert current.id == first.id
    assert current.status == "succeeded"
    assert current.decided_at == first.created_at + timedelta(minutes=3)
    assert sim.charges() == [current]


def test_bank_code_never_fails(sim, clock):
    first = sim.charge("tok_code_never", 24000, "k-1")
    assert first.status == "pending" and first.decided_at is None
    clock.advance(minutes=14, seconds=59)
    assert sim.charges() == [first]
    clock.advance(seconds=1)
    current = sim.get_charge(first.id)
    assert current.id == first.id
    assert current.status == "failed"
    assert current.decided_at == first.created_at + timedelta(minutes=15)


@pytest.mark.parametrize("card", ["tok_other", "tok_code_0", "tok_code_16", "tok_code_05"],
                         ids=["other", "zero", "sixteen", "leading-zero"])
def test_unknown_card(sim, card):
    with pytest.raises(sunbula.UnknownCard) as error:
        sim.charge(card, 24000, "k-1")
    assert isinstance(error.value, ValueError)
    assert sim.charges() == []


@pytest.mark.parametrize(("amount", "key"), [
    (0, "k-1"), (True, "k-1"), (24000, ""), (24000, "k" * 65), (24000, "k 1"), (24000, "clé"),
], ids=["amount-zero", "amount-bool", "key-empty", "key-long", "key-space", "key-accent"])
def test_bad_request(sim, amount, key):
    with pytest.raises(ValueError):
        sim.charge("tok_paid", amount, key)
    assert sim.charges() == []


def test_unknown_charge(sim):
    with pytest.raises(sunbula.UnknownCharge):
        sim.get_charge("ch_000009")


def test_refund_full(sim, clock):
    first = sim.charge("tok_paid", 24000, "k-1")
    refund = sim.refund(first.id, 24000, "k-1")
    assert refund == sunbula.Refund(
        id="re_000001", charge_id=first.id, amount_piastres=24000, key="k-1", created_at=clock.now(),
    )
    assert sim.get_charge(first.id).refunded_piastres == 24000
    assert sim.refunds() == [refund]


def test_refund_repeat(sim):
    charge = sim.charge("tok_paid", 24000, "k-1")
    first = sim.refund(charge.id, 24000, "k-2")
    assert sim.refund(charge.id, 24000, "k-2") == first
    assert sim.get_charge(charge.id).refunded_piastres == 24000
    assert sim.refunds() == [first]


@pytest.mark.parametrize(("card", "amount"), [
    ("tok_code_1", 24000), ("tok_declined", 24000), ("tok_paid", 24001),
], ids=["pending", "declined", "too-much"])
def test_refund_refused(sim, card, amount):
    charge = sim.charge(card, 24000, "k-1")
    with pytest.raises(sunbula.RefundRefused):
        sim.refund(charge.id, amount, "k-2")
    assert sim.refunds() == []
    assert sim.get_charge(charge.id).refunded_piastres == 0


def test_refund_key_apart(sim):
    charge = sim.charge("tok_paid", 24000, "k-1")
    refund = sim.refund(charge.id, 12000, "k-1")
    assert refund.key == charge.key == "k-1"
    repeat = sim.charge("tok_paid", 24000, "k-1")
    assert repeat.id == charge.id and repeat.refunded_piastres == 12000
    assert sim.charges() == [repeat]


def test_get_provider_shared():
    provider = sunbula.get_provider()
    assert isinstance(provider, sunbula.Simulator)
    assert sunbula.get_provider() is provider
