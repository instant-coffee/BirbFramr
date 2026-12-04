"""Compose the 800 x 480 picture: the watercolour plate, a rule around it, and a printed caption.

The plate is dithered into the six inks. The caption and rule are drawn afterwards in solid black on
white, so the lettering stays crisp instead of turning into dither noise.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import dither
from .species import Species, roman

WIDTH, HEIGHT = 800, 480
ART_BOX = (20, 20, 780, 386)  # left, top, right, bottom
RULE_BOX = (12, 12, 787, 393)
CAPTION_TOP = 398

FONT_DIR = Path(__file__).resolve().parent / "fonts"
PLATE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
BLACK, WHITE = dither.INKS.index("black"), dither.INKS.index("white")


@dataclass
class Caption:
    common: str
    sci: str
    plate: int
    corner_top: str  # e.g. "Heard 7:42 am" or "Native bird"
    corner_bottom: str  # e.g. "Thu 25 Dec" or "Winter visitor"


@lru_cache(maxsize=32)
def font(size: int, weight: int = 400, italic: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_DIR / ("EBGaramond-Italic.ttf" if italic else "EBGaramond.ttf")
    f = ImageFont.truetype(str(path), size)
    try:
        f.set_variation_by_axes([weight])
    except (OSError, AttributeError):
        pass  # not a variable font build; use its default weight
    return f


def clock(t: datetime) -> str:
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"


def caption_for(sp: Species, kind: str, heard_at: datetime | None, recently_heard: bool = False) -> Caption:
    if kind == "heard" and heard_at is not None:
        top = f"Heard {clock(heard_at)}"
        bottom = f"{heard_at:%a} {heard_at.day} {heard_at:%b}"
    else:
        top = "Native bird"
        bottom = "Heard here lately" if recently_heard else sp.season_label
    return Caption(sp.common, sp.sci, sp.plate_number, top, bottom)


# --- plates ----------------------------------------------------------------------------------


def find_plate(plates_dir: Path, code: str, pick: int = 0) -> Path | None:
    if not plates_dir.exists():
        return None
    found = sorted(p for p in plates_dir.iterdir() if p.suffix.lower() in PLATE_EXTS and p.stem.split("-")[0] == code)
    return found[pick % len(found)] if found else None


def placeholder_plate(sp: Species, size: tuple[int, int]) -> Image.Image:
    """A soft watercolour wash with the bird's name, used until the real plate exists."""
    w, h = size
    seed = int(hashlib.sha1(sp.code.encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    img = Image.new("RGB", size, (246, 241, 228))
    washes = [(196, 160, 112), (120, 150, 130), (150, 170, 200), (205, 140, 120), (210, 190, 120)]
    for _ in range(9):
        layer = Image.new("L", size, 0)
        d = ImageDraw.Draw(layer)
        cx, cy = rng.randint(0, w), rng.randint(0, h)
        rx, ry = rng.randint(w // 8, w // 3), rng.randint(h // 8, h // 3)
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=rng.randint(60, 120))
        layer = layer.filter(ImageFilter.GaussianBlur(rng.randint(18, 40)))
        img = Image.composite(Image.new("RGB", size, rng.choice(washes)), img, layer)
    d = ImageDraw.Draw(img)
    f_big, f_small = font(54, 500, italic=True), font(24, 500, italic=True)
    d.text((w / 2, h / 2 - 16), sp.common, font=f_big, fill=(60, 52, 44), anchor="mm")
    d.text((w / 2, h / 2 + 36), "plate to come", font=f_small, fill=(90, 80, 70), anchor="mm")
    return img


def load_art(sp: Species, plates_dir: Path | None, size: tuple[int, int], pick: int = 0) -> tuple[Image.Image, bool]:
    """Returns (art fitted to size, is_real_plate)."""
    path = find_plate(plates_dir, sp.code, pick) if plates_dir else None
    if path is None:
        return placeholder_plate(sp, size), False
    with Image.open(path) as im:
        art = ImageOps.exif_transpose(im).convert("RGB")
    return ImageOps.fit(art, size, Image.Resampling.LANCZOS, centering=(0.5, 0.45)), True


# --- caption ---------------------------------------------------------------------------------


def _tracked(draw: ImageDraw.ImageDraw, xy, text: str, f, spacing: float, anchor_right: bool = False) -> None:
    widths = [draw.textlength(ch, font=f) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x, y = xy
    if anchor_right:
        x -= total
    for ch, cw in zip(text, widths):
        draw.text((x, y), ch, font=f, fill=255, anchor="ls")
        x += cw + spacing


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, weight: int, italic: bool, max_w: int, min_size: int):
    while size > min_size and draw.textlength(text, font=font(size, weight, italic)) > max_w:
        size -= 1
    return font(size, weight, italic)


def caption_mask(cap: Caption) -> Image.Image:
    """A 1-bit mask of everything printed in black: the rule and the caption."""
    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    d = ImageDraw.Draw(mask)
    d.rectangle(RULE_BOX, outline=255, width=2)

    centre = WIDTH // 2
    name_f = _fit(d, cap.common, 34, 600, False, 480, 24)
    d.text((centre, CAPTION_TOP + 30), cap.common, font=name_f, fill=255, anchor="ms")
    sci_f = _fit(d, cap.sci, 21, 500, True, 480, 16)
    d.text((centre, CAPTION_TOP + 58), cap.sci, font=sci_f, fill=255, anchor="ms")

    _tracked(d, (24, CAPTION_TOP + 24), "PLATE", font(15, 600), 2.5)
    d.text((24, CAPTION_TOP + 54), roman(cap.plate), font=font(24, 600), fill=255, anchor="ls")

    small = font(19, 500, italic=True)
    d.text((WIDTH - 24, CAPTION_TOP + 26), cap.corner_top, font=small, fill=255, anchor="rs")
    d.text((WIDTH - 24, CAPTION_TOP + 52), cap.corner_bottom, font=small, fill=255, anchor="rs")
    # Threshold the anti-aliased text: crisp black, no grey fringe for the dither to scatter.
    return mask.point(lambda v: 255 if v >= 110 else 0).convert("1")


# --- compose ---------------------------------------------------------------------------------


@dataclass
class Rendered:
    indexed: Image.Image  # "P" image, indices follow dither.INKS
    real_plate: bool

    def device_png(self) -> bytes:
        return _png(dither.to_device(self.indexed))

    def preview_png(self, scale: int = 1) -> bytes:
        return _png(dither.to_preview(self.indexed, scale))

    @property
    def digest(self) -> str:
        return hashlib.sha1(self.indexed.tobytes()).hexdigest()[:12]


def _png(img: Image.Image) -> bytes:
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def compose(sp: Species, cap: Caption, plates_dir: Path | None, pick: int = 0) -> Rendered:
    box_w, box_h = ART_BOX[2] - ART_BOX[0], ART_BOX[3] - ART_BOX[1]
    art, real = load_art(sp, plates_dir, (box_w, box_h), pick)
    art_idx = dither.dither(dither.prepare(art))

    page = Image.new("P", (WIDTH, HEIGHT), WHITE)
    page.putpalette(art_idx.getpalette())
    page.paste(art_idx, ART_BOX[:2])
    page.paste(BLACK, (0, 0, WIDTH, HEIGHT), caption_mask(cap))
    return Rendered(page, real)
