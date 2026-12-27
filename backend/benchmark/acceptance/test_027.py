import pytest
from meter_readings import Reading, iter_readings


def test_all_pairs_of_chunk_boundaries_include_non_bmp_and_crlf():
    payload = "#注\r\n日💡\t0\r\né\t-4".encode()
    for first in range(len(payload) + 1):
        for last in range(first, len(payload) + 1):
            chunks = (payload[:first], b"", payload[first:last], payload[last:])
            assert list(iter_readings(chunks)) == [Reading("日💡", 0), Reading("é", -4)]


def test_yield_before_a_truncated_final_code_point_is_flushed():
    data = iter_readings([b"a\t1\n\xe2", b"\x82"])
    assert next(data) == Reading("a", 1)
    with pytest.raises(UnicodeDecodeError):
        next(data)
