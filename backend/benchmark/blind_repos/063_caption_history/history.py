from captions import Track


class Checkpoints:
    def __init__(self):
        self._versions = {}

    def save(self, label: str, track: Track):
        if not label.strip() or label in self._versions:
            raise ValueError("invalid or duplicate label")
        self._versions[label] = tuple(track.cues)

    def open(self, label: str) -> Track:
        return Track(self._versions[label])

    def labels(self):
        return list(self._versions)
