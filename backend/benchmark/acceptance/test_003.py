from datetime import date

from payroll import Contract, payable_days


def test_period_ending_on_first_contract_day_counts_only_an_open_shift():
    monday = date(2025, 1, 6)
    period_start = date(2024, 12, 30)
    contract = Contract(monday, date(2025, 1, 17))
    assert payable_days(contract, period_start, monday, set()) == 1
    assert payable_days(contract, period_start, monday, {monday}) == 0
