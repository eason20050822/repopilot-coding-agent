from booklet import prepare
from press import Sheet


def test_two_signatures_without_unused_paper():
    first, second = prepare(24, sheets_per_section=3)
    assert [len(first), len(second)] == [3, 3]
    assert first[0] == Sheet((12, 1), (2, 11))
    assert second[-1] == Sheet((20, 17), (18, 19))
    pages = [
        p for section in (first, second) for sheet in section for p in (*sheet.front, *sheet.back)
    ]
    assert sorted(pages) == list(range(1, 25))
