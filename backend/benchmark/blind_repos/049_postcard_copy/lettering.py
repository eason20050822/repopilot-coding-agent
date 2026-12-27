def fill(pattern, values):
    rendered = pattern
    for key, value in values.items():
        rendered = rendered.replace("[[" + key + "]]", str(value))
    return rendered
