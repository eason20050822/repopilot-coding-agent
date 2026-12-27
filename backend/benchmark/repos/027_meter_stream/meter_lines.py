from collections.abc import Iterable, Iterator


def iter_lines(chunks: Iterable[bytes]) -> Iterator[str]:
    """Read LF or CRLF terminated lines, including a final unterminated row."""
    partial = ""
    for chunk in chunks:
        if not chunk:
            continue
        partial += chunk.decode("utf-8")
        rows = partial.split("\n")
        partial = rows.pop()
        for row in rows:
            yield row.removesuffix("\r")

    if partial:
        yield partial.removesuffix("\r")
