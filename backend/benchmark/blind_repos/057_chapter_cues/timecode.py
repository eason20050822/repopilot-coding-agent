import re


STAMP = re.compile(
    r"(?P<hours>[0-9]{2}):(?P<minutes>[0-5][0-9]):(?P<seconds>[0-5][0-9])"
    r"(?:\.(?P<decimal>[0-9]{1,3}))?"
)


def milliseconds(text: str) -> int:
    parts = STAMP.fullmatch(text)
    if parts is None:
        raise ValueError(f"invalid cue time {text!r}")
    seconds = (int(parts["hours"]) * 60 + int(parts["minutes"])) * 60
    seconds += int(parts["seconds"])
    fraction = int(parts["decimal"] or "0")
    return seconds * 1000 + fraction
