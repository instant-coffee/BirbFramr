"""Hub settings, loaded from a TOML file. Every value has a default that suits Gabriola Island."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


@dataclass
class Config:
    # Where the frame lives. Used for sunrise and sunset, seasons and captions.
    location_name: str = "Gabriola Island"
    latitude: float = 49.17
    longitude: float = -123.85
    timezone: str = "America/Vancouver"

    # Which detections count.
    min_confidence: float = 0.7
    exclude: list[str] = field(default_factory=list)  # scientific names to ignore

    # How the picture changes.
    window_minutes: int = 10  # look back this far to find the bird heard most
    hold_minutes: int = 10  # a heard bird stays up at least this long
    idle_minutes: int = 60  # no birds for this long: show a native bird
    fallback_rotate_minutes: int = 180  # change the native bird this often while idle
    night_hold: bool = True  # no changes from dusk to dawn, except night birds (owls)
    night_margin_minutes: int = 30  # how long after sunset / before sunrise counts as night
    include_shore_birds: bool = True  # shore birds in the idle fallback

    # Where detections come from: "birdnetpi", "none".
    source: str = "birdnetpi"
    birdnet_db: str = "~/BirdNET-Pi/scripts/birds.db"

    # Files.
    catalogue: str = str(PACKAGE_DIR / "catalogue" / "gabriola.json")
    plates_dir: str = "~/birdframe/plates"
    output_dir: str = "~/birdframe/out"
    firmware_dir: str = "~/birdframe/firmware"

    # Web server the frame polls.
    host: str = "0.0.0.0"
    port: int = 8080
    tick_seconds: int = 30

    # Battery frames are told how long to sleep (see /frame.json).
    day_check_seconds: int = 300

    def path(self, name: str) -> Path:
        return Path(getattr(self, name)).expanduser()


SECTIONS = ("location", "selection", "birdnet", "paths", "server")


def load(path: str | Path | None) -> Config:
    """Read a TOML file. Keys may sit at the top level or in any of the named sections."""
    cfg = Config()
    if path is None:
        return cfg
    data = tomllib.loads(Path(path).expanduser().read_text())
    flat: dict = {}
    for key, value in data.items():
        if key in SECTIONS and isinstance(value, dict):
            flat.update(value)
        else:
            flat[key] = value
    known = {f.name for f in fields(Config)}
    unknown = set(flat) - known
    if unknown:
        raise ValueError(f"Unknown setting(s) in {path}: {', '.join(sorted(unknown))}")
    for key, value in flat.items():
        setattr(cfg, key, value)
    return cfg
