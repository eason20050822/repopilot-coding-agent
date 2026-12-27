from pathlib import PurePosixPath


def basename(source):
    name = PurePosixPath(source.replace("\\", "/")).name
    if name in {"", ".", ".."}:
        raise ValueError("missing attachment name")
    return name


def bundle_names(sources):
    taken = set()
    for source in sources:
        name = basename(source)
        path = PurePosixPath(name)
        chosen = name
        number = 2
        while chosen.casefold() in taken:
            chosen = f"{path.stem} ({number}){path.suffix}"
            number += 1
        taken.add(chosen.casefold())
        yield chosen
