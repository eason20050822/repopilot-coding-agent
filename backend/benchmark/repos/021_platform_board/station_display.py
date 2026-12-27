from datetime import datetime

from platform_slots import Slot


def departure_board(timetable: list[Slot], instant: datetime) -> dict[int, list[str]]:
    board: dict[int, list[str]] = {}
    for slot in timetable:
        if slot.visible(instant):
            board.setdefault(slot.platform, []).append(slot.train)
    return board


def display_lines(board: dict[int, list[str]]) -> list[str]:
    return [f"{platform:02d} {' / '.join(board[platform])}" for platform in sorted(board)]
