from decimal import Decimal

import pytest

from invoice_import import import_invoice


def test_half_cent_ties():
    invoice = import_invoice([("2.675", 1), ("2.685", 1)])
    assert invoice.lines == (Decimal("2.68"), Decimal("2.68"))


def test_large_unit_price():
    invoice = import_invoice([("9007199254740993.37", 1)])
    assert invoice.total == Decimal("9007199254740993.37")


def test_round_after_multiplication():
    assert import_invoice([("0.004", 3)]).total == Decimal("0.01")


def test_sum_uses_rounded_lines():
    invoice = import_invoice([("0.004", 1), ("0.004", 1)])
    assert invoice.total == Decimal("0.00")


@pytest.mark.parametrize("unit", ["-1.00", "NaN", "Infinity", "two"])
def test_bad_price_rejected(unit):
    with pytest.raises(ValueError):
        import_invoice([(unit, 1)])


def test_quantity_must_be_positive():
    with pytest.raises(ValueError):
        import_invoice([("3.45", 0)])
