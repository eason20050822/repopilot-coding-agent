from capture import Reading, summarize_capture
from time_bins import Clock


def test_adjacent_samples_straddle_a_distant_pretrigger_boundary():
    boundary = 700
    clock = Clock(boundary + 7 * 2**60, 7)
    samples = [Reading(boundary, 2), Reading(boundary - 1, -5)]
    assert summarize_capture(clock, samples) == [(693, 5), (700, 2)]
