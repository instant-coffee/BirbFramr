# Battery power (v2)

Short version: on the stock board, the battery will last days, not months, unless the firmware
does more power work than v1 does. Plan v2 around that.

## Why

The community measurements of this board (Rev 2.0, 4.0 V at the battery connector) are in the
[board package's PPK2 runs](https://github.com/EdenNelson/Waveshare-ESP32-S3-PhotoPainter/tree/main/Measurements):

| State | Current from battery |
| --- | --- |
| Deep sleep, board package defaults | 14.5 mA |
| Awake, everything on | 135 mA |
| One wake cycle (Wi-Fi, fetch, refresh) | 2.28 mAh |

With the 1,500 mAh cell (the size Waveshare's listing describes), deep sleep alone empties it in about
four days. Most of the sleep draw comes from keeping the audio rail (ALDO3) powered so the shared
I2C bus does not lock up; that alone was measured at 11.3 mA.

## What the hub already does for v2

`/frame.json` includes `sleep_seconds`: about 5 minutes in daylight and "until dawn" at night. A
battery frame can wake, ask, redraw only when the picture changed, and sleep for that long.

## Options to explore once the frame is on your desk

1. Drop rails in deep sleep and accept a full re-initialisation on wake. The board package
   documents the risk: ALDO3 off clamps the I2C bus until a power drain, so this needs care and
   testing with the board's register tables.
2. Use the AXP2101's own power-off with an RTC alarm to wake the board, so sleep is near zero.
   Untested on this board as far as I know.
3. Fewer wakes: daytime checks every 15 to 30 minutes instead of 5.

Measure before deciding; a USB power meter on the charging cable gives a rough idea.
