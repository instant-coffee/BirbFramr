"""Where detections come from. BirdNET-Pi writes each detection to a SQLite file; we only read it."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Detection:
    time: datetime  # timezone-aware
    sci: str
    common: str
    confidence: float


class Source(Protocol):
    def fetch_since(self, since: datetime) -> list[Detection]: ...


class NoSource:
    """For running the hub without BirdNET: only native birds are shown."""

    def fetch_since(self, since: datetime) -> list[Detection]:
        return []


class BirdNETPiSource:
    """Reads the `detections` table of BirdNET-Pi (Nachtzuster fork), `~/BirdNET-Pi/scripts/birds.db`.

    Columns used: Date (YYYY-MM-DD), Time (HH:MM:SS, local time), Sci_Name, Com_Name, Confidence.
    """

    def __init__(self, db_path: str | Path, tz: ZoneInfo):
        self.db_path = Path(db_path).expanduser()
        self.tz = tz

    def _connect(self) -> sqlite3.Connection:
        # Read-only, so we can never lock or damage BirdNET-Pi's database.
        return sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5)

    def fetch_since(self, since: datetime) -> list[Detection]:
        if not self.db_path.exists():
            raise FileNotFoundError(f"BirdNET-Pi database not found at {self.db_path}")
        since_local = since.astimezone(self.tz)
        # Compare on date first (indexed), then filter exactly in Python.
        start_day = (since_local - timedelta(days=1)).date().isoformat()
        with self._connect() as con:
            rows = con.execute(
                "SELECT Date, Time, Sci_Name, Com_Name, Confidence FROM detections "
                "WHERE Date >= ? ORDER BY Date, Time",
                (start_day,),
            ).fetchall()
        out = []
        for d, t, sci, common, conf in rows:
            try:
                when = datetime.fromisoformat(f"{d}T{t}").replace(tzinfo=self.tz)
            except ValueError:
                continue
            if when > since:
                out.append(Detection(when, sci, common, float(conf)))
        return out


class ListSource:
    """Detections held in memory. Used by the simulator and the tests."""

    def __init__(self, detections: list[Detection]):
        self.detections = sorted(detections, key=lambda d: d.time)

    def fetch_since(self, since: datetime) -> list[Detection]:
        return [d for d in self.detections if d.time > since]

    def fetch_between(self, since: datetime, until: datetime) -> list[Detection]:
        return [d for d in self.detections if since < d.time <= until]
