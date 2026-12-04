"""The hub loop: read new detections, decide, render, and write the files the frame downloads."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import render
from .config import Config
from .selector import Selector, Shown, State
from .sources import BirdNETPiSource, NoSource, Source
from .species import Catalogue
from .sun import is_night, next_morning

log = logging.getLogger("birdframe")


def make_source(cfg: Config) -> Source:
    if cfg.source == "birdnetpi":
        return BirdNETPiSource(cfg.birdnet_db, ZoneInfo(cfg.timezone))
    if cfg.source == "none":
        return NoSource()
    raise ValueError(f"Unknown source {cfg.source!r}; use 'birdnetpi' or 'none'")


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


@dataclass
class Frame:
    shown: Shown
    digest: str
    real_plate: bool
    caption: render.Caption


class Hub:
    def __init__(self, cfg: Config, source: Source | None = None, seed: int | None = None, persist: bool = True):
        self.cfg = cfg
        self.tz = ZoneInfo(cfg.timezone)
        self.catalogue = Catalogue.load(cfg.catalogue)
        self.source = source if source is not None else make_source(cfg)
        self.out = cfg.path("output_dir")
        self.persist = persist
        self.out.mkdir(parents=True, exist_ok=True)
        self.selector = Selector(cfg, self.catalogue, self._load_state(), seed=seed)
        self.frame: Frame | None = None
        self.cursor: datetime | None = None  # time of the newest detection read so far
        self.last_error: str | None = None

    # --- state ---------------------------------------------------------------------------------

    @property
    def state_path(self) -> Path:
        return self.out / "state.json"

    def _load_state(self) -> State:
        if self.persist and self.state_path.exists():
            try:
                return State.from_json(json.loads(self.state_path.read_text()))
            except (ValueError, KeyError) as exc:
                log.warning("Ignoring unreadable state file: %s", exc)
        return State()

    def _save_state(self) -> None:
        if self.persist:
            _write_atomic(self.state_path, json.dumps(self.selector.state.to_json(), indent=1).encode())

    # --- loop ----------------------------------------------------------------------------------

    def tick(self, now: datetime | None = None) -> bool:
        """One pass. Returns True when the picture changed."""
        now = now or datetime.now(self.tz)
        if self.cursor is None:
            self.cursor = now - timedelta(minutes=self.cfg.window_minutes)
        try:
            detections = [d for d in self.source.fetch_since(self.cursor) if d.time <= now]
            self.last_error = None
        except Exception as exc:  # keep showing the last bird if BirdNET is down
            log.error("Could not read detections: %s", exc)
            self.last_error = str(exc)
            detections = []
        if detections:
            self.cursor = max(d.time for d in detections)
        for sp in self.selector.observe(detections):
            log.info("Heard %s", sp.common)

        shown = self.selector.decide(now)
        if shown is None and self.frame is None and self.selector.state.shown is not None:
            shown = self.selector.state.shown  # restarted: redraw what was up before
        if shown is None:
            self._save_state()
            return False
        self.frame = self.render(shown, now)
        self._save_state()
        log.info("Showing %s (%s)", shown.code, shown.kind)
        return True

    def render(self, shown: Shown, now: datetime) -> Frame:
        sp = self.catalogue.get(shown.code)
        heard_at = shown.heard_at.astimezone(self.tz) if shown.heard_at else None
        cap = render.caption_for(sp, shown.kind, heard_at, self.selector.recently_heard(sp.code, now))
        result = render.compose(sp, cap, self.cfg.path("plates_dir"), pick=now.timetuple().tm_yday)
        frame = Frame(shown, result.digest, result.real_plate, cap)
        _write_atomic(self.out / "frame.png", result.device_png())
        _write_atomic(self.out / "preview.png", result.preview_png())
        _write_atomic(self.out / "frame.json", json.dumps(self.frame_json(frame, now), indent=1).encode())
        return frame

    def sleep_seconds(self, now: datetime) -> int:
        """How long a battery frame may sleep before asking again."""
        if self.cfg.night_hold and is_night(now, self.cfg.latitude, self.cfg.longitude, self.cfg.night_margin_minutes):
            wake = next_morning(now, self.cfg.latitude, self.cfg.longitude, self.cfg.night_margin_minutes)
            return int(min(max((wake - now).total_seconds(), 60), 12 * 3600))
        return self.cfg.day_check_seconds

    def frame_json(self, frame: Frame | None = None, now: datetime | None = None) -> dict:
        frame = frame or self.frame
        now = now or datetime.now(self.tz)
        if frame is None:
            return {"id": None, "sleep_seconds": 60}
        sp = self.catalogue.get(frame.shown.code)
        return {
            "id": frame.digest,
            "image": f"/frame.png?v={frame.digest}",
            "kind": frame.shown.kind,
            "code": sp.code,
            "common": sp.common,
            "sci": sp.sci,
            "caption": [frame.caption.corner_top, frame.caption.corner_bottom],
            "since": frame.shown.since.isoformat(),
            "real_plate": frame.real_plate,
            "sleep_seconds": self.sleep_seconds(now),
        }
