from dataclasses import dataclass

from tags import TagIndex, normalized


@dataclass(frozen=True)
class Article:
    key: str
    title: str
    tags: frozenset


class Shelf:
    def __init__(self):
        self._by_key = {}
        self._tags = TagIndex()

    def save(self, key, title, tags):
        if not key or not title.strip():
            raise ValueError("missing article key or title")
        article = Article(key, title.strip(), normalized(tags))
        self._by_key[key] = article
        self._tags.add(key, article.tags)
        return article

    def remove(self, key):
        article = self._by_key.pop(key)
        self._tags.discard(key, article.tags)

    def tagged(self, tag):
        return [self._by_key[key] for key in self._tags.lookup(tag)]

    def get(self, key):
        return self._by_key[key]
