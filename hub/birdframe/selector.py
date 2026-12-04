"""Decides which bird the frame shows. Pure logic, no I/O, so it is easy to test and simulate.

Rules, in order:
1. A bird heard with enough confidence, and on the local list, is shown. If several were heard in the
   last `window_minutes`, the one heard most often wins (ties: highest confidence, then most recent).
2. A heard bird stays up for at least `hold_minutes` before another heard bird replaces it.
   A native fallback bird is replaced at once.
3. After `idle_minutes` with nothing heard, a native bird for this season is shown, and it changes
   every `fallback_rotate_minutes`. Birds heard here in the last two weeks are favoured.
4. At night (`night_hold`), the picture does not change, except for night birds such as owls.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from .config import Config
from .sources import Detection
from .species import Catalogue, Species
from .sun import is_night

RECENT_DAYS = 14
NO_REPEAT = 6  # do not repeat any of the last N fallback birds if there is a choice


@dataclass
class Shown:
    kind: str  # "heard" | "native"
    code: str
    since: datetime  # when it went up
    heard_at: datetime | None = None  # first detection that put it up (heard only)
    confidence: float | None = None

    def to_json(self) -> dict:
        d = asdict(self)
        d["since"] = self.since.isoformat()
        d["heard_at"] = self.heard_at.isoformat() if self.heard_at else None
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Shown":
        return cls(
            kind=d["kind"],
            code=d["code"],
            since=datetime.fromisoformat(d["since"]),
            heard_at=datetime.fromisoformat(d["heard_at"]) if d.get("heard_at") else None,
            confidence=d.get("confidence"),
        )


@dataclass
class State:
    shown: Shown | None = None
    last_heard: datetime | None = None  # last accepted detection of any species
    last_seen: dict[str, datetime] = field(default_factory=dict)  # code -> last accepted detection
    fallback_history: list[str] = field(default_factory=list)
    recent: list[tuple[datetime, str, float]] = field(default_factory=list)  # (time, code, confidence)

    def to_json(self) -> dict:
        return {
            "shown": self.shown.to_json() if self.shown else None,
            "last_heard": self.last_heard.isoformat() if self.last_heard else None,
            "last_seen": {k: v.isoformat() for k, v in self.last_seen.items()},
            "fallback_history": self.fallback_history[-20:],
            "recent": [(t.isoformat(), c, conf) for t, c, conf in self.recent],
        }

    @classmethod
    def from_json(cls, d: dict) -> "State":
        return cls(
            shown=Shown.from_json(d["shown"]) if d.get("shown") else None,
            last_heard=datetime.fromisoformat(d["last_heard"]) if d.get("last_heard") else None,
            last_seen={k: datetime.fromisoformat(v) for k, v in d.get("last_seen", {}).items()},
            fallback_history=list(d.get("fallback_history", [])),
            recent=[(datetime.fromisoformat(t), c, float(conf)) for t, c, conf in d.get("recent", [])],
        )


class Selector:
    def __init__(self, cfg: Config, catalogue: Catalogue, state: State | None = None, seed: int | None = None):
        self.cfg = cfg
        self.catalogue = catalogue
        self.state = state or State()
        self.rng = random.Random(seed)
        self.exclude = {e.lower() for e in cfg.exclude}
        self.rejected: list[tuple[Detection, str]] = []  # for the status page

    # --- input -------------------------------------------------------------------------------

    def observe(self, detections: list[Detection]) -> list[Species]:
        """Add new detections. Returns the species that were accepted."""
        accepted = []
        for det in detections:
            sp = self.catalogue.find(det.sci, det.common)
            reason = None
            if det.confidence < self.cfg.min_confidence:
                reason = f"confidence {det.confidence:.2f} below {self.cfg.min_confidence:.2f}"
            elif sp is None:
                reason = "not on the local species list"
            elif sp.sci.lower() in self.exclude or det.sci.lower() in self.exclude:
                reason = "excluded in settings"
            if reason:
                self.rejected = (self.rejected + [(det, reason)])[-50:]
                continue
            self.state.recent.append((det.time, sp.code, det.confidence))
            self.state.last_seen[sp.code] = max(det.time, self.state.last_seen.get(sp.code, det.time))
            if self.state.last_heard is None or det.time > self.state.last_heard:
                self.state.last_heard = det.time
            accepted.append(sp)
        return accepted

    # --- decision ----------------------------------------------------------------------------

    def is_night(self, now: datetime) -> bool:
        return self.cfg.night_hold and is_night(
            now, self.cfg.latitude, self.cfg.longitude, self.cfg.night_margin_minutes
        )

    def decide(self, now: datetime) -> Shown | None:
        """Returns the new thing to show, or None if the picture should stay as it is."""
        st = self.state
        window = timedelta(minutes=self.cfg.window_minutes)
        st.recent = [r for r in st.recent if now - r[0] <= window and r[0] <= now]

        night = self.is_night(now)
        candidates = st.recent
        if night:
            candidates = [r for r in candidates if self.catalogue.get(r[1]).night]

        if candidates:
            code, first_heard, conf = self._most_heard(candidates)
            shown = st.shown
            if shown and shown.kind == "heard" and shown.code == code:
                return None  # same bird still singing
            held = shown is not None and shown.kind == "heard" and now - shown.since < timedelta(
                minutes=self.cfg.hold_minutes
            )
            if held:
                return None
            return self._show(Shown("heard", code, now, heard_at=first_heard, confidence=conf))

        shown = st.shown
        if shown is None:
            return self._show(self._native(now))
        if night:
            return None
        if shown.kind == "heard":
            quiet_since = st.last_heard or shown.since
            if now - quiet_since >= timedelta(minutes=self.cfg.idle_minutes):
                return self._show(self._native(now))
            return None
        if now - shown.since >= timedelta(minutes=self.cfg.fallback_rotate_minutes):
            return self._show(self._native(now))
        return None

    def _most_heard(self, rows: list[tuple[datetime, str, float]]) -> tuple[str, datetime, float]:
        stats: dict[str, list] = {}
        for t, code, conf in rows:
            s = stats.setdefault(code, [0, 0.0, t, t])  # count, best conf, first, last
            s[0] += 1
            s[1] = max(s[1], conf)
            s[2] = min(s[2], t)
            s[3] = max(s[3], t)
        code = max(stats, key=lambda c: (stats[c][0], stats[c][1], stats[c][3]))
        return code, stats[code][2], stats[code][1]

    def _native(self, now: datetime) -> Shown:
        month = now.month
        pool = [
            s for s in self.catalogue.species
            if s.present_in(month) and (self.cfg.include_shore_birds or s.group != "shore")
        ]
        current = self.state.shown.code if self.state.shown else None
        recent_fallbacks = set(self.state.fallback_history[-NO_REPEAT:]) | {current}
        fresh = [s for s in pool if s.code not in recent_fallbacks] or [s for s in pool if s.code != current] or pool
        cutoff = now - timedelta(days=RECENT_DAYS)
        weights = [3.0 if self.state.last_seen.get(s.code, cutoff) > cutoff else 1.0 for s in fresh]
        pick = self.rng.choices(fresh, weights=weights, k=1)[0]
        self.state.fallback_history.append(pick.code)
        return Shown("native", pick.code, now)

    def _show(self, shown: Shown) -> Shown:
        self.state.shown = shown
        return shown

    # --- for battery frames ------------------------------------------------------------------

    def recently_heard(self, code: str, now: datetime) -> bool:
        seen = self.state.last_seen.get(code)
        return seen is not None and now - seen <= timedelta(days=RECENT_DAYS)
