from pathlib import Path

import pytest

from wadiline import sunbula

DOCS = Path(__file__).resolve().parents[1] / "docs"


@pytest.mark.parametrize("sentence", [
    "An app booking is sold when the app confirms a successful payment and its hold is still active at that moment.",
    "The passenger pays the fare for their leg and passenger type, as in fares.md.",
    "A declined card does not end the hold. The passenger may try another card until the hold ends.",
    "A passenger is never charged twice for one booking.",
], ids=["rule-01", "rule-02", "rule-03", "rule-04"])
def test_payment_passage(sentence):
    assert sentence in (DOCS / "rules" / "payments.md").read_text(encoding="utf-8")


def test_bank_code_minutes():
    assert sunbula.BANK_CODE_MINUTES == 15
    assert "15 minutes" in (DOCS / "sunbula.md").read_text(encoding="utf-8")
