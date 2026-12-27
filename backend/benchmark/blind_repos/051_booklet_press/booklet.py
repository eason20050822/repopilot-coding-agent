from press import Sheet, fold_order


def prepare(page_count: int, *, sheets_per_section: int = 4) -> list[list[Sheet]]:
    if page_count < 0 or sheets_per_section < 1:
        raise ValueError("invalid print dimensions")
    capacity = 4 * sheets_per_section
    sections = []
    for start in range(1, page_count + 1, capacity):
        end = min(start + capacity, page_count + 1)
        sections.append(fold_order(list(range(start, end))))
    return sections
