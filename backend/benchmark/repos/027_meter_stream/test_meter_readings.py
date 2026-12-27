import pytest

from meter_readings import Reading, iter_readings


def test_export_with_comments_and_final_row_without_newline():
    data = "# 夜间读数\n\n车库\t720\n阳台\t-50".encode()
    assert list(iter_readings([data])) == [Reading("车库", 720), Reading("阳台", -50)]


def test_ascii_fields_and_crlf_split_across_packets():
    chunks = [b"West ", b"Wing\t1", b"", b"5\r", b"\nLift\t40\n"]
    assert list(iter_readings(chunks)) == [Reading("West Wing", 15), Reading("Lift", 40)]


def test_each_possible_packet_boundary():
    payload = "仓库\t10\r\nCafé\t80\n".encode()
    expected = [Reading("仓库", 10), Reading("Café", 80)]
    for i in range(len(payload) + 1):
        assert list(iter_readings([payload[:i], payload[i:]])) == expected


def test_one_byte_at_a_time_with_empty_reads():
    payload = "🔋储能\t-7".encode()
    packets = (part for byte in payload for part in (bytes([byte]), b""))
    assert list(iter_readings(packets)) == [Reading("🔋储能", -7)]


def test_first_record_ready_before_more_data_arrives():
    def feed():
        yield b"Lobby\t6\n" + "泵".encode()[:1]
        yield "泵".encode()[1:] + b"\t34\n"

    chunks = feed()
    rows = iter_readings(chunks)
    assert next(rows) == Reading("Lobby", 6)
    assert next(chunks) == "泵".encode()[1:] + b"\t34\n"


def test_invalid_row_number_counts_comments():
    with pytest.raises(ValueError, match="invalid meter row 3"):
        list(iter_readings([b"# header\n\nBoiler\tunknown\n"]))


@pytest.mark.parametrize("bad", [b"\xff\t5\n", b"Annex\t9\n\xe6\xb3"])
def test_corrupt_or_truncated_utf8_is_rejected(bad):
    with pytest.raises(UnicodeDecodeError):
        list(iter_readings([bad]))
