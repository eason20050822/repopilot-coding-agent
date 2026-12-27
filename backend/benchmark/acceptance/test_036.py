from keyword_watch import KeywordWatch


def test_alternation_metacharacters_are_literal_and_longest_first():
    phrases = ["a", "a.b", "x|y", "q?", "end$", r"\d+", "c++", "z["]
    watch = KeywordWatch(phrases)
    assert watch.mentions(r"A.B  x|Y  Q?  End$  \d+  c++  z[  a.b") == [
        "A.B",
        "x|Y",
        "Q?",
        "End$",
        r"\d+",
        "c++",
        "z[",
    ]
    assert watch.mentions("azb  y  qq  end  7777  z1") == []
