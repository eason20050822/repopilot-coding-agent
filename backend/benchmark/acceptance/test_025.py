from excerpt_export import Excerpt, export_excerpt
from line_selection import Selection


def test_blank_stop_line_is_counted_only_in_review_mode():
    document = "intro\n\noutro"
    review = export_excerpt("notes", document, Selection(0, 1, "review"))
    batch = export_excerpt("notes", document, Selection(0, 1, "batch"))
    assert review == Excerpt("notes", "intro\n", 2)
    assert batch == Excerpt("notes", "intro", 1)


def test_single_blank_line_is_a_nonempty_review_selection():
    result = export_excerpt("notes", "intro\n\noutro", Selection(1, 1, "review"))
    assert result == Excerpt("notes", "", 1)
