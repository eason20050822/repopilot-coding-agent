from decimal import Decimal as D

from ledger import stock_value
from receipt import PrintLine, receipt


def test_fractional_rates_on_mixed_invoice():
    jobs = [
        PrintLine("Insert", D("0.009"), 5),
        PrintLine("Overrun", D("0.041"), -5),
        PrintLine("Paper", D("0.023"), 1),
    ]
    assert receipt(iter(jobs)) == [
        ("Insert", D("0.05")),
        ("Overrun", D("-0.21")),
        ("Paper", D("0.02")),
        ("Total", D("-0.14")),
    ]


def test_same_rate_on_inventory_and_receipt():
    rate = D("0.025")
    assert stock_value([(rate, 9)]) == D("0.22")
    assert PrintLine("Label", rate, 9).charge() == D("0.23")
