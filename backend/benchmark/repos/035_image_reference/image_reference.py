import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ImageReference:
    repository: str
    tag: str | None
    digest: str | None

    def render(self, default_tag: str) -> str:
        tag = self.tag
        if tag is None and self.digest is None:
            tag = default_tag
        result = self.repository
        if tag:
            result += f":{tag}"
        if self.digest:
            result += f"@{self.digest}"
        return result


def parse_image_ref(text: str) -> ImageReference:
    name, pinned, digest = text.strip().partition("@")
    if pinned and not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("invalid image digest")

    repository, tagged, tag = name.partition(":")
    if not repository or repository.endswith("/") or re.search(r"\s", repository):
        raise ValueError("invalid repository")
    if tagged and not re.fullmatch(r"[\w][\w.-]{0,127}", tag, re.ASCII):
        raise ValueError("invalid image tag")
    return ImageReference(repository, tag or None, digest or None)
