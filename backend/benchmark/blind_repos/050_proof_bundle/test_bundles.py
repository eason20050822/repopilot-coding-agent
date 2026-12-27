from bundles import Upload, assemble


def test_keep_original_numbered_name():
    files = [
        Upload("Map.pdf", b"a"),
        Upload("MAP.PDF", b"b"),
        Upload("Map (2).pdf", b"c"),
    ]
    assert assemble(files) == [
        ("Map.pdf", b"a"), ("MAP (3).PDF", b"b"), ("Map (2).pdf", b"c")
    ]


def test_skip_a_number_which_has_already_appeared():
    files = [Upload(name, b"x") for name in ("Page", "Page (2)", "page")]
    assert [name for name, _ in assemble(files)] == ["Page", "Page (2)", "page (3)"]


def test_preserve_unique_names_and_upload_order():
    files = [Upload("Zed.png", b"z"), Upload("alpha.jpg", b"a")]
    assert assemble(iter(files)) == [("Zed.png", b"z"), ("alpha.jpg", b"a")]


def test_only_last_extension_is_separated():
    files = [Upload("cover.tar.gz", b"1"), Upload("cover.tar.gz", b"2")]
    assert assemble(files)[1] == ("cover.tar (2).gz", b"2")


def test_flatten_upload_paths():
    files = [Upload("a/Logo.png", b"1"), Upload(r"b\logo.PNG", b"2")]
    assert assemble(files) == [("Logo.png", b"1"), ("logo (2).PNG", b"2")]


def test_extensionless_files():
    files = [Upload("NOTICE", b"a"), Upload("Notice", b"b"), Upload("NOTICE", b"c")]
    assert assemble(files) == [("NOTICE", b"a"), ("Notice (2)", b"b"), ("NOTICE (3)", b"c")]


def test_empty_bundle():
    assert assemble([]) == []
