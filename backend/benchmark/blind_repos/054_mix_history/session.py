from collections.abc import Callable

from mixer import Mix


class Session:
    def __init__(self):
        self.board = Mix()
        self._past: list[Mix] = []
        self._future: list[Mix] = []

    def edit(self, operation: Callable[[Mix], None]) -> None:
        draft = Mix(self.board.channels.copy())
        operation(draft)
        self._past.append(self.board)
        self.board = draft

    def undo(self) -> bool:
        if not self._past:
            return False
        self._future.append(self.board)
        self.board = self._past.pop()
        return True

    def redo(self) -> bool:
        if not self._future:
            return False
        self._past.append(self.board)
        self.board = self._future.pop()
        return True
