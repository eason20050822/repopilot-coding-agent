class LoanBook:
    def __init__(self):
        self._owners: dict[str, str] = {}
        self._kits: dict[str, set[str]] = {}

    def holder(self, tag: str) -> str | None:
        return self._owners.get(tag)

    def equipment(self, crew: str) -> tuple[str, ...]:
        return tuple(sorted(self._kits.get(crew, ())))

    def assign(self, tag: str, crew: str) -> None:
        if not crew.strip():
            raise ValueError("a crew name is required")
        self._owners[tag] = crew
        self._kits.setdefault(crew, set()).add(tag)

    def release(self, tag: str) -> None:
        crew = self._owners.pop(tag)
        kit = self._kits[crew]
        kit.remove(tag)
        if not kit:
            del self._kits[crew]
