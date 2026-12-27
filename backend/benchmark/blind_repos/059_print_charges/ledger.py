from collections.abc import Iterable
from decimal import Decimal, ROUND_HALF_EVEN


CENT = Decimal("0.01")


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def stock_value(lots: Iterable[tuple[Decimal, int]]) -> Decimal:
    balance = sum((unit_cost * count for unit_cost, count in lots), Decimal(0))
    return cents(balance)
