import csv
import re


_KEY = re.compile(r"[a-z][a-z0-9_.-]*")


def read_entries(lines):
    for number, line in enumerate(lines, 1):
        content = line.partition("#")[0].strip()
        if not content:
            continue
        try:
            row = next(csv.reader([content], skipinitialspace=True, strict=True))
        except csv.Error as error:
            raise ValueError(f"line {number}: invalid CSV") from error
        if len(row) != 2 or not _KEY.fullmatch(row[0]):
            raise ValueError(f"line {number}: expected key and text")
        yield row[0], row[1]
