from dataclasses import dataclass

from pipe_format import fields


@dataclass(frozen=True)
class Crate:
    code: str
    name: str
    note: str
    count: int


def read_manifest(text):
    crates = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            code, name, note, amount = fields(line)
            if not code or not name:
                raise ValueError("missing code or name")
            count = int(amount)
            if count < 1:
                raise ValueError("invalid count")
            crates.append(Crate(code, name, note, count))
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}") from exc
    return crates
