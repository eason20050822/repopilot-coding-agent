from entries import read_entries


class Glossary:
    def __init__(self, lines):
        self._labels = {}
        for key, label in read_entries(lines):
            if key in self._labels:
                raise ValueError(f"duplicate entry: {key}")
            self._labels[key] = label

    def label(self, key, fallback=None):
        if key in self._labels:
            return self._labels[key]
        return key if fallback is None else fallback

    def keys_for(self, prefix):
        return sorted(key for key in self._labels if key.startswith(prefix))
