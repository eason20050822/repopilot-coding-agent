"""Only the issue is given to a solver. No fixture carries its repair."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

REPOS = Path(__file__).resolve().parent / "repos"
BLIND = REPOS.with_name("blind_repos")
Category = Literal["boundary", "state", "async", "parsing", "regression"]


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[0-9]{3}$")
    category: Category
    title: str = Field(min_length=3, max_length=100)
    issue: str = Field(min_length=12, max_length=1000)


def _read(root: Path) -> dict[str, tuple[Case, Path]]:
    cases: dict[str, tuple[Case, Path]] = {}
    for manifest in sorted(root.glob("[0-9][0-9][0-9]_*/case.json")):
        case = Case.model_validate_json(manifest.read_bytes())
        if case.id != manifest.parent.name[:3] or case.id in cases:
            raise ValueError(f"Ambiguous case id: {manifest}")
        cases[case.id] = (case, manifest.parent)
    return cases


def catalog() -> dict[str, tuple[Case, Path]]:
    """The fixed historical corpus for the original v1/v2 replication."""
    return _read(REPOS)


def available() -> dict[str, tuple[Case, Path]]:
    """Public CLI, API and replay catalog, including the post-freeze split."""
    original, held_out = catalog(), _read(BLIND)
    if original.keys() & held_out.keys():
        raise ValueError("Overlapping experiment splits")
    return {**original, **held_out}


def lookup(case_id: str) -> tuple[Case, Path]:
    try:
        return available()[case_id]
    except KeyError as exc:
        raise ValueError(f"Unknown case {case_id}") from exc
