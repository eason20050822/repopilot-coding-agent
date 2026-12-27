from dataclasses import dataclass
from decimal import Decimal

from quoted_price import line_total


@dataclass(frozen=True)
class Invoice:
    lines: tuple[Decimal, ...]
    total: Decimal


def import_invoice(rows: list[tuple[str, int]]) -> Invoice:
    lines = tuple(line_total(price, count) for price, count in rows)
    return Invoice(lines, sum(lines, start=Decimal("0.00")))
