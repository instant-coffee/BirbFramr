"""Desktop simulator: replay a day of detections through the real hub code and save every picture.

    birdframe simulate --date 2026-12-25 --out sim-out
    birdframe simulate --scenario my-day.json --out sim-out

The output folder gets one preview PNG per change, a contact sheet, and an index.html timeline.
"""

from __future__ import annotations

import html
import json
import random
import shutil
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from .config import Config
from .hub import Hub
from .render import font
from .sources import Detection, ListSource
from .species import Catalogue
from .sun import sun_times


def synthetic_day(cfg: Config, cat: Catalogue, day: date, seed: int = 1) -> list[Detection]:
    """A plausible day: a dawn chorus, a busy morning, a quiet afternoon, an owl after dark, plus noise."""
    tz = ZoneInfo(cfg.timezone)
    rng = random.Random(seed)
    rise, sset = sun_times(day, cfg.latitude, cfg.longitude, tz)
    month = day.month
    singers = [s for s in cat.species if s.present_in(month) and not s.night and s.group == "land"]
    owls = [s for s in cat.species if s.night]
    out: list[Detection] = []

    def burst(sp, start: datetime, n: int, conf=(0.72, 0.95)):
        t = start
        for _ in range(n):
            out.append(Detection(t, sp.sci, sp.common, round(rng.uniform(*conf), 2)))
            t += timedelta(seconds=rng.randint(20, 120))

    # Dawn chorus: several species overlapping.
    t = rise - timedelta(minutes=20)
    for sp in rng.sample(singers, k=min(5, len(singers))):
        burst(sp, t, rng.randint(3, 8))
        t += timedelta(minutes=rng.randint(8, 18))
    # Morning: a visitor every half hour or so.
    t = rise + timedelta(hours=1, minutes=30)
    while t < rise + timedelta(hours=4):
        burst(rng.choice(singers), t, rng.randint(1, 4))
        t += timedelta(minutes=rng.randint(20, 50))
    # Afternoon: one long quiet spell (fallback kicks in), then a late flurry.
    t = sset - timedelta(minutes=50)
    burst(rng.choice(singers), t, rng.randint(2, 5))
    # After dark: an owl.
    if owls:
        burst(rng.choice(owls), sset + timedelta(hours=2), 3, conf=(0.75, 0.9))
    # Noise the hub must ignore: low confidence, and things BirdNET reports that are not local birds.
    for _ in range(12):
        sp = rng.choice(singers)
        when = datetime.combine(day, time(rng.randint(7, 17), rng.randint(0, 59)), tz)
        out.append(Detection(when, sp.sci, sp.common, round(rng.uniform(0.3, 0.6), 2)))
    for label in ("Engine", "Dog", "Siren"):
        when = datetime.combine(day, time(rng.randint(9, 16), rng.randint(0, 59)), tz)
        out.append(Detection(when, label, label, 0.9))
    return sorted(out, key=lambda d: d.time)


def load_scenario(path: Path, tz: ZoneInfo) -> tuple[date, list[Detection]]:
    """JSON: {"date": "2026-12-25", "detections": [{"time": "07:42", "sci": "...", "common": "...", "confidence": 0.86}]}"""
    data = json.loads(path.read_text())
    day = date.fromisoformat(data["date"])
    dets = []
    for row in data["detections"]:
        hh, mm, *ss = (int(x) for x in row["time"].split(":"))
        when = datetime.combine(day, time(hh, mm, ss[0] if ss else 0), tz)
        dets.append(Detection(when, row.get("sci", ""), row.get("common", row.get("sci", "")), float(row.get("confidence", 0.9))))
    return day, dets


def simulate(cfg: Config, out_dir: Path, day: date | None = None, scenario: Path | None = None, seed: int = 1) -> list[dict]:
    tz = ZoneInfo(cfg.timezone)
    cat = Catalogue.load(cfg.catalogue)
    if scenario:
        day, detections = load_scenario(scenario, tz)
    else:
        day = day or date.today()
        detections = synthetic_day(cfg, cat, day, seed)

    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_hub"
    sim_cfg = replace(cfg, output_dir=str(work))
    hub = Hub(sim_cfg, source=ListSource(detections), seed=seed, persist=False)

    changes = []
    t = datetime.combine(day, time(0, 0), tz)
    end = t + timedelta(days=1)
    while t < end:
        if hub.tick(t):
            fj = hub.frame_json(now=t)
            name = f"{len(changes):02d}-{t:%H%M}-{fj['code']}.png"
            shutil.copy(work / "preview.png", out_dir / name)
            changes.append({"time": t.strftime("%H:%M"), "file": name, **fj})
        t += timedelta(minutes=1)
    shutil.rmtree(work, ignore_errors=True)

    _contact_sheet(out_dir, changes)
    _report(out_dir, day, detections, changes, cat)
    (out_dir / "detections.json").write_text(json.dumps(
        [{"time": d.time.strftime("%H:%M:%S"), "sci": d.sci, "common": d.common, "confidence": d.confidence} for d in detections],
        indent=1,
    ))
    return changes


def _contact_sheet(out_dir: Path, changes: list[dict], cols: int = 3, thumb_w: int = 400) -> None:
    if not changes:
        return
    thumb_h = thumb_w * 480 // 800
    label_h = 28
    rows = (len(changes) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (thumb_w + 12) + 12, rows * (thumb_h + label_h + 12) + 12), (250, 248, 242))
    d = ImageDraw.Draw(sheet)
    f = font(18, 500)
    for i, ch in enumerate(changes):
        x = 12 + (i % cols) * (thumb_w + 12)
        y = 12 + (i // cols) * (thumb_h + label_h + 12)
        with Image.open(out_dir / ch["file"]) as im:
            sheet.paste(im.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS), (x, y))
        d.text((x, y + thumb_h + 4), f"{ch['time']}  {ch['common']} ({ch['kind']})", font=f, fill=(40, 40, 40))
    sheet.save(out_dir / "contact-sheet.png")


def _report(out_dir: Path, day: date, detections: list[Detection], changes: list[dict], cat: Catalogue) -> None:
    items = "".join(
        f"<li><b>{c['time']}</b> {html.escape(c['common'])} <i>({c['kind']})</i><br>"
        f"<img src='{c['file']}' width=400 alt='{html.escape(c['common'])}'></li>"
        for c in changes
    )
    dets = "".join(
        f"<tr><td>{d.time:%H:%M:%S}</td><td>{html.escape(d.common)}</td><td>{d.confidence:.2f}</td>"
        f"<td>{'local' if cat.find(d.sci, d.common) else 'not local'}</td></tr>"
        for d in detections
    )
    (out_dir / "index.html").write_text(
        f"<!doctype html><meta charset=utf-8><title>Bird frame simulation {day}</title>"
        "<style>body{font:15px Georgia,serif;max-width:900px;margin:24px auto;padding:0 16px}"
        "ol{list-style:none;padding:0}li{margin:0 0 18px}td{padding:2px 8px}</style>"
        f"<h1>Simulated day: {day:%A %d %B %Y}</h1><p>{len(changes)} picture changes from {len(detections)} detections.</p>"
        f"<ol>{items}</ol><h2>Detections fed in</h2><table>{dets}</table>"
    )
