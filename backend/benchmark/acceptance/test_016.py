from receiving import Receipt, receive_batch


def test_concatenated_scans_and_trailing_spaces_are_rejected_in_order():
    scans = [
        ("BL-9999AZ-0000", 12),
        ("AZ-0000", 3),
        ("AZ-0000 ", 8),
        ("BL-9999", 1),
        ("AZ-0000", 2),
    ]
    assert receive_batch(scans) == Receipt({"AZ-0000": 5, "BL-9999": 1}, [0, 2])
