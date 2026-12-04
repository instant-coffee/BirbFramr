# Plates

One watercolour illustration per species, named by the species code from
`hub/birdframe/catalogue/gabriola.json`: for example `vartho.png` for Varied Thrush.
Add `vartho-2.png` and so on for alternates; the hub rotates between them by date.

Until a plate exists, the hub draws a soft placeholder with the bird's name, so the frame always
works.

## Making them

`birdframe prompts --out prompts.csv` writes one prompt per species. Each one asks for the same
style, so the set looks like it came from one book:

> A vintage natural-history book plate: a hand-painted watercolour of a Varied Thrush (Ixoreus
> naevius), accurate field-guide plumage, perched naturally on a mossy Douglas-fir or Garry oak
> branch, soft washes with fine ink linework, plain off-white watercolour paper background,
> generous empty space around the bird, in the style of 19th-century ornithological illustration,
> no text, no border, landscape 16:9.

Tips:

- **Landscape, about 16:9**, at least 1600 px wide. The hub crops to 760 x 366 around the centre,
  a little above middle.
- **Plain pale background.** The hub turns paper tones into clean white on the panel.
- **Strong colour and dark linework** survive six inks best; very pale washes dither to speckle.
- **Check each bird against a photo** (e.g. Cornell's All About Birds). Image models often get
  wing bars, eye rings and bill shape wrong.
- Preview with `birdframe render vartho --out renders` and look at `vartho-preview.png`.
