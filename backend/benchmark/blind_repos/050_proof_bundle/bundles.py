from dataclasses import dataclass

from filenames import bundle_names


@dataclass(frozen=True)
class Upload:
    source: str
    data: bytes


def assemble(uploads):
    files = tuple(uploads)
    output_names = bundle_names(upload.source for upload in files)
    return [(name, upload.data) for name, upload in zip(output_names, files)]
