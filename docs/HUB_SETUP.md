# Setting up the hub

The hub is a Raspberry Pi 4 or 5 (2 GB or more) at your parents' house, with a USB microphone outside
under cover. It runs two things: BirdNET-Pi, which identifies birds, and `birdframe-hub`, which
turns detections into pictures for the frame.

## Shopping list (order now for Christmas)

- Raspberry Pi 4 or 5, official power supply, 32 GB or larger microSD (A2 class), a case
- A USB microphone that tolerates the outdoors, or a lavalier mic on a USB sound card, plus a USB
  extension long enough to reach a sheltered spot outside (under an eave, out of rain and wind)

## 1. Raspberry Pi OS

Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager. In its settings, set the hostname
to `birdhub`, a user (these notes assume `pi`), the Wi-Fi, and turn on SSH.

## 2. BirdNET-Pi

Follow the install in [Nachtzuster/BirdNET-Pi](https://github.com/Nachtzuster/BirdNET-Pi). Then, in its
web UI (`http://birdhub.local`), under Settings:

- Latitude `49.17`, Longitude `-123.85` (Gabriola Island)
- Confidence 0.7 to start. The hub applies its own threshold too (`min_confidence`)
- Pick your microphone as the audio input

Let it run for a few days. `birdframe check` (below) shows what it hears and what the frame would show.

## 3. birdframe-hub

```bash
sudo apt install -y python3-venv git
git clone <your copy of this repo> ~/birdframe-src
python3 -m venv ~/birdframe/.venv
~/birdframe/.venv/bin/pip install ~/birdframe-src/hub
cp ~/birdframe-src/hub/config.example.toml ~/birdframe/config.toml
mkdir -p ~/birdframe/plates && cp ~/birdframe-src/plates/*.png ~/birdframe/plates/ 2>/dev/null

~/birdframe/.venv/bin/birdframe -c ~/birdframe/config.toml check    # reads birds.db
sudo cp ~/birdframe-src/hub/systemd/birdframe-hub.service /etc/systemd/system/
sudo systemctl enable --now birdframe-hub
```

Open `http://birdhub.local:8080` to see what the frame is showing and why.

Give the Pi a fixed address in your parents' router (a DHCP reservation), and use that address as
`hub_url` in the firmware. It is more reliable than `birdhub.local`.

## 4. Reaching it from home

Install [Tailscale](https://tailscale.com) on the Pi and your laptop. Then from anywhere:

- `ssh pi@birdhub` to update the hub: `git pull`, `pip install`, `sudo systemctl restart birdframe-hub`
- Add or replace plates in `~/birdframe/plates/` (the next picture uses them)
- Publish frame firmware with `birdframe publish-firmware` (see firmware/README.md)

## Keeping the clock right

Pictures show the time a bird was heard, so the Pi's clock and time zone matter.
`timedatectl` should show `America/Vancouver` with NTP active. Keep `tzdata` updated with regular
`sudo apt upgrade`: time zone rules for BC can change.
