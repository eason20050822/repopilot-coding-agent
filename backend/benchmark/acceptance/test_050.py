from bundles import Upload, assemble


def test_numbering_gaps_case_and_flattened_source_names():
    sources = [
        "a/slide.psd",
        "b/Slide.PSD",
        "c/slide.psd",
        "d/SLIDE (2).PSD",
        "e/Slide (4).psd",
        "f/Slide.PSD",
    ]
    result = assemble(Upload(source, bytes([i])) for i, source in enumerate(sources))
    assert result == [
        ("slide.psd", b"\x00"),
        ("Slide (3).PSD", b"\x01"),
        ("slide (5).psd", b"\x02"),
        ("SLIDE (2).PSD", b"\x03"),
        ("Slide (4).psd", b"\x04"),
        ("Slide (6).PSD", b"\x05"),
    ]


def test_hidden_filename_does_not_lose_first_character():
    files = [Upload(name, b"") for name in [".proof", ".Proof", ".PROOF (2)"]]
    assert [name for name, _ in assemble(files)] == [".proof", ".Proof (3)", ".PROOF (2)"]
