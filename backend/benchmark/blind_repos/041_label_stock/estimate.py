from stock import Label, Strip


def capacity(strip: Strip, label: Label) -> int:
    pitch = label.width + label.gap
    return strip.printable // pitch


def strips_required(quantity: int, strip: Strip, label: Label) -> int:
    if quantity < 0:
        raise ValueError("quantity cannot be negative")
    if quantity == 0:
        return 0
    slots = capacity(strip, label)
    if not slots:
        raise ValueError("label does not fit on stock")
    return (quantity + slots - 1) // slots
