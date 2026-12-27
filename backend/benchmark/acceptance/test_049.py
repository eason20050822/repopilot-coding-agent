from lettering import fill
from postcards import Postcard


def test_mutual_references_are_text_regardless_of_mapping_order():
    pairs = [("left", "[[right]]"), ("right", "[[left]]")]
    for values in (dict(pairs), dict(reversed(pairs))):
        assert fill("[[left]]/[[right]]/[[unused]]", values) == ("[[right]]/[[left]]/[[unused]]")


def test_placeholders_on_both_sides_of_card():
    card = Postcard("[[recipient]] [[edition]]", "[[city]] and [[message]]")
    assert card.proof("[[message]]", "hello", "[[edition]]", 4) == (
        "[[message]] 4",
        "[[edition]] and hello",
    )
