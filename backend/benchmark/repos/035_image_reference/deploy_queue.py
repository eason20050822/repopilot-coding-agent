from collections.abc import Iterable

from image_reference import parse_image_ref


def pull_queue(images: Iterable[str], default_tag: str = "latest") -> list[str]:
    seen = set()
    queue = []
    for raw in images:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        reference = parse_image_ref(raw).render(default_tag)
        if reference not in seen:
            queue.append(reference)
            seen.add(reference)
    return queue
