def read_field(line: str) -> tuple[str, str]:
    key, value = line.split(":")
    if not key.strip() or not value.strip():
        raise ValueError("Missing name or value")
    return key.strip().lower(), value.strip()


def parse_descriptor(lines: list[str]) -> dict[str, str]:
    fields = {}
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, value = read_field(line)
        if name in fields:
            raise ValueError(f"Repeated field {name}")
        fields[name] = value
    return fields
