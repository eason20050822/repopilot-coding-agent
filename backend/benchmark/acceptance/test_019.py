from keyword_index import KeywordIndex
from keyword_text import Match


def test_case_folding_and_accent_normalization_share_one_record_set():
    index = KeywordIndex()
    index.add("Cafe\u0301 Straße", 8)
    index.add("CAFÉ STRASSE", 3)
    index.add("café strasse", 8)
    index.add("Cafe Straße", 5)
    assert index.search("café   STRASSE") == Match("Cafe\u0301 Straße", (3, 8))
    assert index.search("cafe strasse") == Match("Cafe Straße", (5,))
