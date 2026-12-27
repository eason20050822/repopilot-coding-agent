from dataclasses import dataclass

from adjustments import seconds


@dataclass(frozen=True)
class Result:
    bib: str
    elapsed: int
    corrections: tuple[str, ...] = ()

    @property
    def adjusted(self):
        value = self.elapsed + sum(seconds(item) for item in self.corrections)
        if value < 0:
            raise ValueError("finish before start")
        return value


def standings(results):
    return sorted(results, key=lambda result: (result.adjusted, result.bib))
