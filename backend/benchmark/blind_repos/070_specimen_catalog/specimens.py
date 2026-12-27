from dataclasses import dataclass


@dataclass(frozen=True)
class Specimen:
    accession: str
    name: str
    mass_mg: int | None

    def __post_init__(self):
        if not self.accession.strip() or not self.name.strip():
            raise ValueError("incomplete specimen record")
        if self.mass_mg is not None and self.mass_mg < 0:
            raise ValueError("negative weight")

    @property
    def name_key(self):
        return self.name.strip().casefold(), self.accession
