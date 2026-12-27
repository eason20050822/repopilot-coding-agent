def fields(line):
    result = []
    for part in line.split("|"):
        part = part.strip()
        if part.startswith('"'):
            if len(part) < 2 or not part.endswith('"'):
                raise ValueError("unclosed quoted field")
            part = part[1:-1]
        result.append(part)
    if len(result) != 4:
        raise ValueError("expected four columns")
    return result
