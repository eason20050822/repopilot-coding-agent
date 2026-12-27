import re
from collections.abc import Iterable


class KeywordWatch:
    def __init__(self, phrases: Iterable[str]):
        unique = {text.strip() for text in phrases if text.strip()}
        if not unique:
            raise ValueError("at least one keyword is required")
        ordered = sorted(unique, key=len, reverse=True)
        alternatives = "|".join(ordered)
        self.pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)

    def mentions(self, text: str) -> list[str]:
        """Keep the original spelling of the first mention in the ticket."""
        seen = set()
        matches = []
        for match in self.pattern.finditer(text):
            mention = match.group()
            key = mention.casefold()
            if key not in seen:
                seen.add(key)
                matches.append(mention)
        return matches
