import pytest
from glossary import Glossary


def test_literal_hashes_and_doubled_quotes_next_to_comment_marker():
    lines = [
        'part.code,"X""#4, #5"""# note with " and #',
        'part.bin,"##"# note',
        "part.ref,Alpha# not part of the text",
    ]
    glossary = Glossary(lines)
    assert glossary.label("part.code") == 'X"#4, #5"'
    assert glossary.label("part.bin") == "##"
    assert glossary.label("part.ref") == "Alpha"


def test_unterminated_field_with_a_hash_still_rejected():
    with pytest.raises(ValueError, match="line 1"):
        Glossary(['part, "Box #12'])
