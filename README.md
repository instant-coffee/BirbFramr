# Bird Frame

A postcard-sized colour e-ink frame that shows a vintage watercolour plate of the bird singing outside.
When nothing has sung for an hour, it shows a native bird of Gabriola Island for the season.

``` typescript
outdoor mic ──► Raspberry Pi "hub" ──────────────► ESP32-S3 PhotoPainter frame
                BirdNET-Pi identifies the song     asks the hub every minute,
                birdframe-hub picks the bird,      downloads the picture when it
                draws plate + caption, dithers     changes, refreshes the panel
                to the panel's six inks            updates its own firmware from the hub
```

All of the bird logic runs on the hub, in Python. The frame firmware only fetches and draws a
picture, so most improvements never need the frame to be touched.

## What is here

| Folder | What it is |
| --- | --- |
| `hub/` | The hub: reads BirdNET-Pi detections, chooses the bird, renders the 800 x 480 picture, serves it to the frame. Includes the desktop simulator and tests. |
| `firmware/` | ESPHome firmware for the Waveshare ESP32-S3 PhotoPainter. |
| `plates/` | Where the watercolour illustrations go, one per species, with the prompt to make them. |
| `docs/` | Hub setup, the checklist for the day the frame arrives, and battery notes for v2. |

## Try it on your laptop now (no hardware needed)

```bash
cd hub
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'

pytest                                     # 25 tests
birdframe simulate --date 2026-12-25 --out sim-out
open sim-out/index.html                    # every picture the frame would show that day
```

Run the hub as the frame will see it, with no BirdNET yet (native birds only):

```bash
printf 'source = "none"\nplates_dir = "../plates"\noutput_dir = "out"\n' > dev.toml
birdframe -c dev.toml serve
# open http://localhost:8080
```

Render one bird: `birdframe render "Varied Thrush" --heard 7:42 --out renders`

## The plan

1. **Now to Dec 22:** make the plates, set up the hub Pi with BirdNET-Pi ([docs/HUB_SETUP.md](docs/HUB_SETUP.md)), simulate and tune.
2. **Dec 22, frame arrives:** flash it over USB and check colours and orientation ([docs/ARRIVAL_DAY.md](docs/ARRIVAL_DAY.md)).
3. **Christmas:** hub and mic at your parents' house, frame on the shelf. Updates reach both over the internet.
4. **v2:** battery power. Read [docs/BATTERY.md](docs/BATTERY.md) first: the board draws more in sleep than you might expect.

## Credits

- Board support: [EdenNelson/Waveshare-ESP32-S3-PhotoPainter](https://github.com/EdenNelson/Waveshare-ESP32-S3-PhotoPainter) (GPL-3.0), pulled in as an ESPHome package.
- Bird identification: [BirdNET-Pi](https://github.com/Nachtzuster/BirdNET-Pi). The BirdNET model is CC BY-NC-SA 4.0: fine for a gift, not for selling frames.
- Caption font: EB Garamond (SIL Open Font License, `hub/birdframe/fonts/OFL.txt`).
