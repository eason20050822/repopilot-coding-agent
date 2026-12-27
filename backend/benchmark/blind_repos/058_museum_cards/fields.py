import re


KEY = re.compile("[A-Za-z][A-Za-z_]*")


def read_fields(record: str) -> dict[str, str]:
    fields = {}
    for part in record.split(";"):
        name, sep, raw = part.partition("=")
        name = name.strip().lower()
        if not sep or not KEY.fullmatch(name):
            raise ValueError("invalid field")
        if name in fields:
            raise ValueError(f"duplicate field {name}")
        value = raw.strip()
        if value.startswith('"'):
            if len(value) < 2 or not value.endswith('"'):
                raise ValueError("unclosed quotation")
            value = value[1:-1]
        fields[name] = value
    return fields
