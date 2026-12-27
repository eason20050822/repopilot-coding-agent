from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from ledger import cents


@dataclass(frozen=True)
class PrintLine:
    description: str
    rate: Decimal
    copies: int

    def charge(self) -> Decimal:
        return cents(self.rate * self.copies)


def receipt(lines: Iterable[PrintLine]) -> list[tuple[str, Decimal]]:
    result = [(line.description, line.charge()) for line in lines]
    total = sum((amount for _, amount in result), Decimal("0.00"))
    result.append(("Total", total))
    return result
