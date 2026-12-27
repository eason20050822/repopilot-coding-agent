from loans import LoanBook


class ToolDesk:
    def __init__(self, inventory: dict[str, str]):
        self._inventory = dict(inventory)
        self._loans = LoanBook()

    def issue(self, tag: str, crew: str) -> None:
        if tag not in self._inventory:
            raise KeyError(tag)
        if self._loans.holder(tag) is not None:
            raise ValueError("tool already checked out")
        self._loans.assign(tag, crew)

    def hand_over(self, tag: str, sender: str, receiver: str) -> None:
        if self._loans.holder(tag) != sender:
            raise ValueError("sender does not hold tool")
        self._loans.assign(tag, receiver)

    def check_in(self, tag: str) -> None:
        self._loans.release(tag)

    def checklist(self, crew: str) -> list[str]:
        return [f"{tag} {self._inventory[tag]}" for tag in self._loans.equipment(crew)]
