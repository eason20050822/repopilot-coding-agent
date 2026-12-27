import json

import pytest
from setlist import load_set


def test_numeric_types_remain_distinct_from_flags():
    for bad in [True, False, 0, 88.5, "1"]:
        rows = [{"title": "Loop", "tempo": bad, "encore": True}]
        with pytest.raises(ValueError, match="track 1: invalid tempo"):
            load_set(json.dumps(rows))
    (track,) = load_set('[{"title":"Loop","tempo":1,"encore":true}]')
    assert type(track.tempo) is int and track.tempo == 1 and track.encore is True
