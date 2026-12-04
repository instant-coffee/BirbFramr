"""Turn a full-colour picture into the six inks of a Spectra 6 (E6) e-paper panel.

Two palettes matter:
- DEVICE: the pure RGB values we write into the PNG the frame downloads. ESPHome's Spectra E6 driver
  maps each pixel to the nearest ink by which RGB channels are above 128, so pure values map exactly.
- APPEARANCE: roughly how each ink actually looks on the panel (muted, not pure). Dithering against
  these gives a truer result, and the preview images use them so you see what the panel will show.
  They are approximate; tune them once the real panel is on your desk.
"""

from __future__ import annotations

from PIL import Image, ImageEnhance

INKS = ("black", "white", "yellow", "red", "blue", "green")

DEVICE = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "yellow": (255, 255, 0),
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 255, 0),
}

APPEARANCE = {
    "black": (35, 34, 38),
    "white": (226, 224, 214),
    "yellow": (222, 204, 52),
    "red": (164, 38, 34),
    "blue": (38, 74, 152),
    "green": (54, 98, 66),
}

# Panel native codes (as the controller numbers them), for anyone writing raw framebuffers.
NATIVE_CODE = {"black": 0, "white": 1, "yellow": 2, "red": 3, "blue": 5, "green": 6}


def _palette_image(colours: dict[str, tuple[int, int, int]]) -> Image.Image:
    flat: list[int] = []
    for ink in INKS:
        flat.extend(colours[ink])
    flat.extend([0, 0, 0] * (256 - len(INKS)))
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


def prepare(img: Image.Image, saturation: float = 1.35, contrast: float = 1.12, white_point: int = 238) -> Image.Image:
    """Boost an illustration so it survives six inks. Watercolour paper turns to clean white."""
    img = img.convert("RGB")
    img = ImageEnhance.Color(img).enhance(saturation)
    img = ImageEnhance.Contrast(img).enhance(contrast)
    if white_point < 255:
        scale = 255 / white_point
        img = img.point(lambda v: min(255, int(v * scale)))
    return img


def dither(img: Image.Image, method: str = "floyd-steinberg") -> Image.Image:
    """Return a "P" image whose indices follow INKS. Colours are matched against APPEARANCE."""
    mode = Image.Dither.FLOYDSTEINBERG if method == "floyd-steinberg" else Image.Dither.NONE
    return img.convert("RGB").quantize(palette=_palette_image(APPEARANCE), dither=mode)


def with_palette(indexed: Image.Image, colours: dict[str, tuple[int, int, int]]) -> Image.Image:
    """Re-colour an indexed image (indices follow INKS) with the given palette."""
    out = indexed.copy()
    flat: list[int] = []
    for ink in INKS:
        flat.extend(colours[ink])
    flat.extend([0, 0, 0] * (256 - len(INKS)))
    out.putpalette(flat)
    return out


def to_device(indexed: Image.Image) -> Image.Image:
    return with_palette(indexed, DEVICE)


def to_preview(indexed: Image.Image, scale: int = 1) -> Image.Image:
    out = with_palette(indexed, APPEARANCE).convert("RGB")
    if scale != 1:
        out = out.resize((out.width * scale, out.height * scale), Image.Resampling.NEAREST)
    return out


def pack_native(indexed: Image.Image) -> bytes:
    """Two pixels per byte, high nibble first, in the panel's own colour codes (192,000 bytes at 800x480)."""
    lut = [NATIVE_CODE[ink] for ink in INKS]
    px = indexed.tobytes()
    out = bytearray((len(px) + 1) // 2)
    for i in range(0, len(px) - 1, 2):
        out[i // 2] = (lut[px[i]] << 4) | lut[px[i + 1]]
    if len(px) % 2:
        out[-1] = lut[px[-1]] << 4
    return bytes(out)
