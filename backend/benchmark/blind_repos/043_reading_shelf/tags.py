from collections import defaultdict


def normalized(tags):
    return frozenset(tag.strip().casefold() for tag in tags if tag.strip())


class TagIndex:
    def __init__(self):
        self._members = defaultdict(set)

    def add(self, key, tags):
        for tag in normalized(tags):
            self._members[tag].add(key)

    def discard(self, key, tags):
        for tag in normalized(tags):
            members = self._members.get(tag)
            if members:
                members.discard(key)
                if not members:
                    del self._members[tag]

    def lookup(self, tag):
        return sorted(self._members.get(tag.strip().casefold(), ()))
