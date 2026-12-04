# The day the frame arrives (Dec 22)

Aim: picture on the panel within an hour, then three days of soak testing before Christmas.

## Before you plug it in

- **Never hold the PWR button for 6 seconds or more.** It cuts a power rail the whole I2C bus depends
  on, and the only fix is unplugging USB and the battery for over a minute. A short press is fine.
- Leave the factory firmware on for a minute and look at its demo picture. It shows what the panel's
  colours really look like.

## 1. Tools on your Mac (15 min, can do this now)

```bash
python3 -m venv ~/esphome-venv && . ~/esphome-venv/bin/activate
pip install esphome
cd birdframe/firmware
cp secrets.example.yaml secrets.yaml      # fill in both Wi-Fi networks and two passwords
esphome compile birdframe.yaml            # first build downloads the toolchain: 10 to 20 min
```

Do the compile before the 22nd so any problem shows up early.

## 2. Run a hub on your laptop

```bash
cd birdframe/hub && . .venv/bin/activate
birdframe -c dev.toml serve               # see README for dev.toml
```

Find your laptop's IP (`ipconfig getifaddr en0`) and set `hub_url: "http://<that ip>:8080"` in
`birdframe.yaml` for now.

## 3. Flash over USB

```bash
esphome run birdframe.yaml                # pick the USB serial port when asked
```

Watch the log. Within a minute you should see `Downloaded picture ..., refreshing panel`, and the
panel takes about 15 to 20 seconds to redraw.

If the log shows `photopainter_power: event=boot result=failed stage=pmic_probe`, unplug USB and the
battery for a full minute, then try again (see the board package README).

## 4. Check, then adjust

| Check | If it is wrong |
| --- | --- |
| Picture is upside down in your new frame | In `birdframe.yaml`, add `rotation: 0°` under the `!extend photopainter_display` block |
| Colours differ from `preview.png` | Photograph the panel in daylight, then edit `APPEARANCE` in `hub/birdframe/dither.py` to match. That makes previews honest and dithering better |
| Lettering looks broken up | Raise the threshold in `render.caption_mask` or the caption font sizes |
| KEY button | A press redraws the current picture now |

## 5. Test a remote update

1. Change `firmware_version` to `"0.1.1"` and run `esphome compile birdframe.yaml`.
2. `birdframe -c dev.toml publish-firmware .esphome/build/birdframe/.pioenvs/birdframe/firmware.ota.bin --version 0.1.1`
3. Restart the frame (it checks about 10 seconds after booting, then every 6 hours). The log should
   show `New firmware on the hub; installing`, then it reboots into 0.1.1.

## 6. Switch to the real hub

Set `hub_url` to the hub Pi's address, put the parents' Wi-Fi in `secrets.yaml`, and upload once more.
From then on, updates go through the hub.

## Soak test, Dec 22 to 24

- Leave it running overnight: no refreshes at night unless an owl calls.
- Turn the hub off for an hour: the frame should keep its picture and log `Hub not reachable`.
- Turn your Wi-Fi off: after a few minutes the frame offers the "Bird Frame Setup" network.
