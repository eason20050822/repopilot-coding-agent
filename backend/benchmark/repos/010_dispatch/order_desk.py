from order_events import OrderEvents


class OrderDesk:
    def __init__(self):
        self.events = OrderEvents()
        self._confirmed: dict[str, int] = {}

    def confirm(self, order_id: str, amount: int) -> bool:
        if order_id in self._confirmed:
            return False
        if amount <= 0:
            raise ValueError("amount must be positive")
        self._confirmed[order_id] = amount
        self.events.notify(order_id)
        return True

    def total(self) -> int:
        return sum(self._confirmed.values())
