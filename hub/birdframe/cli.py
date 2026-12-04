"""Command line: `birdframe serve | simulate | render | prompts | check`."""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config as config_mod
from .render import caption_for, compose
from .species import Catalogue

PROMPT = (
    "A vintage natural-history book plate: a hand-painted watercolour of a {common} ({sci}), "
    "accurate field-guide plumage, perched naturally on {perch}, soft washes with fine ink linework, "
    "plain off-white watercolour paper background, generous empty space around the bird, "
    "in the style of 19th-century ornithological illustration, no text, no border, landscape 16:9."
)
PERCH = {"shore": "a weathered driftwood log by the shore", "night": "a mossy Douglas-fir branch at dusk"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="birdframe", description="Bird song frame hub")
    p.add_argument("-c", "--config", help="TOML settings file (defaults suit Gabriola Island)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("serve", help="run the hub: read BirdNET, render, and serve the frame")

    s = sub.add_parser("simulate", help="replay a day and save every picture the frame would show")
    s.add_argument("--date", type=date.fromisoformat, help="day to simulate (default today)")
    s.add_argument("--scenario", type=Path, help="JSON file of detections instead of a made-up day")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", type=Path, default=Path("sim-out"))

    r = sub.add_parser("render", help="render one bird to PNG files")
    r.add_argument("species", help="code, common or scientific name")
    r.add_argument("--heard", help="HH:MM to caption it as heard; omit for a native bird")
    r.add_argument("--out", type=Path, default=Path("."))

    pr = sub.add_parser("prompts", help="write a CSV of image prompts, one per species")
    pr.add_argument("--out", type=Path, default=Path("prompts.csv"))

    ck = sub.add_parser("check", help="read the BirdNET-Pi database and show what the hub would accept")
    ck.add_argument("--hours", type=float, default=24)

    pf = sub.add_parser("publish-firmware", help="offer a firmware build to the frame over the air")
    pf.add_argument("binary", type=Path, help="firmware.ota.bin from `esphome compile`")
    pf.add_argument("--version", required=True, help="must match firmware_version in birdframe.yaml")
    pf.add_argument("--summary", default="")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(message)s")
    cfg = config_mod.load(args.config)
    tz = ZoneInfo(cfg.timezone)

    if args.cmd == "serve":
        from .hub import Hub
        from .server import serve

        serve(Hub(cfg))
    elif args.cmd == "simulate":
        from .sim import simulate

        changes = simulate(cfg, args.out, args.date, args.scenario, args.seed)
        for c in changes:
            print(f"{c['time']}  {c['common']:<28} {c['kind']}")
        print(f"\n{len(changes)} pictures. Open {args.out / 'index.html'} or {args.out / 'contact-sheet.png'}")
    elif args.cmd == "render":
        cat = Catalogue.load(cfg.catalogue)
        sp = cat.get(args.species) if cat.find(args.species) is None else cat.find(args.species)
        heard_at = None
        if args.heard:
            hh, mm = (int(x) for x in args.heard.split(":"))
            heard_at = datetime.now(tz).replace(hour=hh, minute=mm, second=0, microsecond=0)
        res = compose(sp, caption_for(sp, "heard" if heard_at else "native", heard_at), cfg.path("plates_dir"))
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / f"{sp.code}.png").write_bytes(res.device_png())
        (args.out / f"{sp.code}-preview.png").write_bytes(res.preview_png())
        print(f"Wrote {args.out / sp.code}.png and -preview.png ({'real plate' if res.real_plate else 'placeholder'})")
    elif args.cmd == "prompts":
        cat = Catalogue.load(cfg.catalogue)
        with args.out.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "common", "sci", "prompt"])
            for sp in cat.species:
                perch = PERCH.get("night" if sp.night else sp.group, "a mossy Douglas-fir or Garry oak branch")
                w.writerow([f"{sp.code}.png", sp.common, sp.sci, PROMPT.format(common=sp.common, sci=sp.sci, perch=perch)])
        print(f"Wrote {len(cat.species)} prompts to {args.out}")
    elif args.cmd == "check":
        from datetime import timedelta

        from .hub import make_source
        from .selector import Selector

        cat = Catalogue.load(cfg.catalogue)
        dets = make_source(cfg).fetch_since(datetime.now(tz) - timedelta(hours=args.hours))
        sel = Selector(cfg, cat)
        accepted = sel.observe(dets)
        print(f"{len(dets)} detections in the last {args.hours:g} h; {len(accepted)} would be shown.")
        for det, why in sel.rejected[-20:]:
            print(f"  skipped {det.time:%H:%M} {det.common} ({det.confidence:.2f}): {why}")
    elif args.cmd == "publish-firmware":
        from .firmware import publish

        manifest = publish(cfg.path("firmware_dir"), args.binary, args.version, args.summary)
        print(f"Published {args.version}; the frame installs it at its next update check. Manifest: {manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
