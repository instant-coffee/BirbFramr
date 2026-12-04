# Frame firmware

ESPHome configuration for the Waveshare ESP32-S3 PhotoPainter. Board support (power rails, panel,
I2C recovery) comes from the community package pinned at `v1.0.0`; this file adds the bird frame
behaviour:

- joins one of two Wi-Fi networks, or opens a "Bird Frame Setup" hotspot if neither is reachable
- every minute, reads `<hub>/frame.json`; when its `id` changes, downloads `<hub>/frame.png` and
  refreshes the panel
- keeps the current picture if the hub is down (e-ink holds it with no power)
- KEY button redraws now
- checks `<hub>/firmware/manifest.json` 10 seconds after boot and every 6 hours, and installs any
  version different from its own

## Build

```bash
cp secrets.example.yaml secrets.yaml   # fill in
esphome compile birdframe.yaml
esphome run birdframe.yaml             # first time: over USB
```

## Releasing an update to the frame

1. Change `firmware_version` in `birdframe.yaml` (for example `"0.1.1"`).
2. `esphome compile birdframe.yaml`
3. Copy `.esphome/build/birdframe/.pioenvs/birdframe/firmware.ota.bin` to the hub and run
   `birdframe -c ~/birdframe/config.toml publish-firmware firmware.ota.bin --version 0.1.1`

The frame picks it up within 6 hours, or at once if someone unplugs and replugs it. Publishing an
older version rolls back.

## Status

The configuration validates with ESPHome 2026.11.2 (`esphome config`). It has not yet run on the
real board.
