from decimal import Decimal

from invoice_import import Invoice, import_invoice


def test_multiplication_produces_ties_that_round_in_opposite_directions():
    invoice = import_invoice([("0.0025", 2), ("0.0025", 6)])
    assert invoice == Invoice((Decimal("0.00"), Decimal("0.02")), Decimal("0.02"))


def test_prices_just_above_and_below_a_half_cent_remain_distinct():
    invoice = import_invoice([("1.02499999999999999", 1), ("1.02500000000000001", 1)])
    assert invoice.lines == (Decimal("1.02"), Decimal("1.03"))
