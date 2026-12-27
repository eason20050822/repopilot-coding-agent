from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN


CENT = Decimal("0.01")


def parse_unit(text: str) -> Decimal:
    try:
        amount = Decimal(float(text.strip()))
    except (ValueError, InvalidOperation) as exc:
        raise ValueError("Malformed price") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid price")
    return amount


def line_total(price: str, quantity: int) -> Decimal:
    if quantity < 1:
        raise ValueError("Invalid quantity")
    subtotal = parse_unit(price) * quantity
    return subtotal.quantize(CENT, rounding=ROUND_HALF_EVEN)
