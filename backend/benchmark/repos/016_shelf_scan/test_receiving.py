import pytest

from receiving import Receipt, receive_batch


@pytest.mark.parametrize("suffix", ["!", "9", "\n"])
def test_corrupt_scan_does_not_change_valid_totals(suffix):
    receipt = receive_batch([("RD-0004", 3), ("RD-0004" + suffix, 80), ("RD-0004", 2)])
    assert receipt == Receipt({"RD-0004": 5}, [1])


def test_valid_shelves_are_sorted_and_zero_padded():
    receipt = receive_batch([("XB-0501", 5), ("AE-0000", 1), ("XB-0501", 2)])
    assert list(receipt.quantities.items()) == [("AE-0000", 1), ("XB-0501", 7)]


def test_non_ascii_digits_and_lowercase_rejected():
    assert receive_batch([("BX-２０２１", 1), ("ab-1000", 2)]) == Receipt({}, [0, 1])


def test_empty_batch():
    assert receive_batch([]) == Receipt({}, [])


def test_nonpositive_counts_are_not_restocked():
    assert receive_batch([("AP-8000", 0), ("AP-8001", -5)]) == Receipt({}, [0, 1])
