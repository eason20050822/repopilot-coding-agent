import pytest

from link_fields import Link, parse_links
from sync_pages import PageLinks, page_links


CURRENT = "https://api.example.org/items?page=2"


def test_empty_header_marks_end_of_feed():
    assert page_links(CURRENT, "  ") == PageLinks(None, None, None)


def test_multiple_relations_and_relative_targets():
    header = '<?page=1>; rel=prev, </items?page=3>; REL = "next last"'
    assert page_links(CURRENT, header) == PageLinks(
        "https://api.example.org/items?page=1",
        "https://api.example.org/items?page=3",
        "https://api.example.org/items?page=3",
    )


def test_first_matching_relation_wins():
    links = page_links(CURRENT, "</a>; rel=next, </b>; rel=next")
    assert links.following == "https://api.example.org/a"


def test_malformed_target_is_rejected():
    with pytest.raises(ValueError, match="target"):
        parse_links("/items?page=3; rel=next")


def test_comma_in_cursor_survives_following_link():
    header = '</items?after=a,b>; rel="next", </end>; rel=last'
    assert page_links(CURRENT, header) == PageLinks(
        None, "https://api.example.org/items?after=a,b", "https://api.example.org/end"
    )


def test_semicolon_inside_target_stays_in_the_path():
    assert parse_links("</items;rev=2?p=1>; rel=prev") == [
        Link("/items;rev=2?p=1", {"rel": "prev"})
    ]


def test_quoted_parameter_can_include_both_delimiters():
    header = '</north>; title="North; sales, Q1"; rel=next, </end>; rel=last'
    assert parse_links(header) == [
        Link("/north", {"title": "North; sales, Q1", "rel": "next"}),
        Link("/end", {"rel": "last"}),
    ]


def test_escaped_quotes_do_not_end_the_title():
    header = r'</start>; title="Say \"yes, please\"; go"; rel=prev, </next>; rel=next'
    previous, following = parse_links(header)
    assert previous.parameters == {"title": 'Say "yes, please"; go', "rel": "prev"}
    assert following == Link("/next", {"rel": "next"})
