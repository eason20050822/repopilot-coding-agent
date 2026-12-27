import re


_CLOCK = re.compile(r"([+-]?[0-9]{1,3}):([0-5][0-9])")


def seconds(entry: str) -> int:
    match = _CLOCK.fullmatch(entry.strip())
    if match is None:
        raise ValueError(f"bad adjustment: {entry!r}")
    minutes, remainder = map(int, match.groups())
    if minutes < 0:
        remainder = -remainder
    return minutes * 60 + remainder
