from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Sheet:
    front: tuple[Optional[int], Optional[int]]
    back: tuple[Optional[int], Optional[int]]


def fold_order(pages: list[int]) -> list[Sheet]:
    if not pages:
        return []
    blanks = 4 - len(pages) % 4
    stack = [*pages, *([None] * blanks)]
    sheets = []
    low, high = 0, len(stack) - 1
    while low < high:
        sheets.append(Sheet((stack[high], stack[low]), (stack[low + 1], stack[high - 1])))
        low += 2
        high -= 2
    return sheets
