from decimal import Decimal as D

from ledger import stock_value
from receipt import PrintLine, receipt


def test_charge_at_half_a_cent():
    assert PrintLine("Flyers", D("0.105"), 1).charge() == D("0.11")


def test_credit_at_half_a_cent():
    assert PrintLine("Refund", D("0.025"), -5).charge() == D("-0.13")


def test_round_the_line_after_multiplication():
    assert PrintLine("Cards", D("0.014"), 3).charge() == D("0.04")


def test_total_matches_printed_amounts():
    lines = [PrintLine("Text", D("0.016"), 1), PrintLine("Cover", D("0.016"), 1)]
    assert receipt(lines) == [("Text", D("0.02")), ("Cover", D("0.02")), ("Total", D("0.04"))]


def test_return_offsets_purchase():
    lines = [PrintLine("Poster", D("3.19"), 2), PrintLine("Return", D("3.19"), -1)]
    assert receipt(lines)[-1] == ("Total", D("3.19"))


def test_no_copies():
    assert receipt([]) == [("Total", D("0.00"))]


def test_stock_balance_rounds_ties_to_even():
    assert stock_value([(D("0.105"), 1)]) == D("0.10")
    assert stock_value([(D("0.115"), 1)]) == D("0.12")


def test_inventory_is_valued_as_one_balance():
    assert stock_value([(D("0.014"), 1), (D("2.014"), 1)]) == D("2.03")
