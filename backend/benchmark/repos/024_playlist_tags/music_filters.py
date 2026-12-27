from dataclasses import dataclass


@dataclass(frozen=True)
class Filters:
    required: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()

    def matches(self, tags: frozenset[str]) -> bool:
        formats_ok = all(item in tags for item in self.required)
        styles_ok = all(item in tags for item in self.styles)
        if not formats_ok:
            return False
        if not self.styles:
            return True
        return styles_ok
