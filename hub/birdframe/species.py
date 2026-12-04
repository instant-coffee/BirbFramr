"""The local species list: names, seasons, and plate numbers."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SUMMER_MONTHS = range(4, 10)  # April to September


@dataclass(frozen=True)
class Species:
    code: str
    common: str
    sci: str
    presence: str = "resident"  # resident | summer | winter
    aliases: tuple[str, ...] = ()
    group: str = "land"  # land | shore
    night: bool = False  # sings at night (owls): may change the picture after dark
    plate_number: int = 0

    def present_in(self, month: int) -> bool:
        if self.presence == "resident":
            return True
        if self.presence == "summer":
            return month in SUMMER_MONTHS
        if self.presence == "winter":
            return month not in SUMMER_MONTHS
        raise ValueError(f"{self.code}: unknown presence {self.presence!r}")

    @property
    def season_label(self) -> str:
        return {
            "resident": "Here all year",
            "summer": "Summer visitor",
            "winter": "Winter visitor",
        }[self.presence]


def _norm(name: str) -> str:
    return " ".join(name.lower().replace("’", "'").split())


@dataclass
class Catalogue:
    location: str
    species: list[Species]
    _index: dict[str, Species] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        for sp in self.species:
            for name in (sp.sci, sp.common, sp.code, *sp.aliases):
                self._index[_norm(name)] = sp

    @classmethod
    def load(cls, path: str | Path) -> "Catalogue":
        data = json.loads(Path(path).read_text())
        species = []
        for i, row in enumerate(data["species"], start=1):
            species.append(
                Species(
                    code=row["code"],
                    common=row["common"],
                    sci=row["sci"],
                    presence=row.get("presence", "resident"),
                    aliases=tuple(row.get("aliases", ())),
                    group=row.get("group", "land"),
                    night=bool(row.get("night", False)),
                    plate_number=i,
                )
            )
        codes = [s.code for s in species]
        if len(codes) != len(set(codes)):
            raise ValueError("Duplicate species code in catalogue")
        return cls(location=data.get("location", ""), species=species)

    def find(self, sci: str | None = None, common: str | None = None) -> Species | None:
        """Match a BirdNET detection. Scientific name first, since common names change more often."""
        for name in (sci, common):
            if name:
                sp = self._index.get(_norm(name))
                if sp:
                    return sp
        return None

    def get(self, code: str) -> Species:
        sp = self._index.get(_norm(code))
        if sp is None:
            raise KeyError(code)
        return sp


def roman(n: int) -> str:
    out = []
    for value, glyph in (
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
        (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ):
        while n >= value:
            out.append(glyph)
            n -= value
    return "".join(out)
