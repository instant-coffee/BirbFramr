import json
import sqlite3
import threading
import urllib.request
from dataclasses import replace
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from birdframe import dither
from birdframe.config import Config, load
from birdframe.hub import Hub
from birdframe.render import caption_for, compose
from birdframe.selector import Selector
from birdframe.server import make_handler
from birdframe.sim import simulate, synthetic_day
from birdframe.sources import BirdNETPiSource, Detection, ListSource
from birdframe.species import Catalogue, roman
from birdframe.sun import is_night, sun_times

TZ = ZoneInfo("America/Vancouver")
DAY = date(2026, 12, 25)


def at(hh, mm=0, day=DAY):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ)


@pytest.fixture
def cfg(tmp_path):
    return Config(output_dir=str(tmp_path / "out"), plates_dir=str(tmp_path / "plates"), firmware_dir=str(tmp_path / "fw"))


@pytest.fixture
def cat(cfg):
    return Catalogue.load(cfg.catalogue)


def det(t, common, conf=0.9, cat=None):
    sp = cat.find(common=common) if cat else None
    return Detection(t, sp.sci if sp else common, common, conf)


# --- species ---------------------------------------------------------------------------------


def test_catalogue_matches_by_scientific_name_and_alias(cat):
    assert cat.find("Troglodytes pacificus").code == "pacwre"
    assert cat.find("Corvus caurinus").code == "amecro"  # old Northwestern Crow name
    assert cat.find(None, "pacific wren").code == "pacwre"
    assert cat.find("Passer domesticus", "House Sparrow") is None


def test_seasons(cat):
    assert cat.get("vartho").present_in(12) and not cat.get("vartho").present_in(6)
    assert cat.get("swathr").present_in(6) and not cat.get("swathr").present_in(12)
    assert all(s.present_in(m) for s in cat.species if s.presence == "resident" for m in range(1, 13))


def test_roman():
    assert [roman(n) for n in (1, 4, 9, 14, 40, 46)] == ["I", "IV", "IX", "XIV", "XL", "XLVI"]


# --- sun -------------------------------------------------------------------------------------


def test_sun_times_are_plausible():
    rise, sset = sun_times(date(2026, 6, 21), 49.17, -123.85, TZ)
    assert 4 <= rise.hour <= 6 and 20 <= sset.hour <= 22
    assert is_night(at(2), 49.17, -123.85) and not is_night(at(13), 49.17, -123.85)


# --- selector --------------------------------------------------------------------------------


def make_sel(cfg, cat, **over):
    return Selector(replace(cfg, **over), cat, seed=3)


def test_first_decision_is_a_native_bird(cfg, cat):
    sel = make_sel(cfg, cat)
    shown = sel.decide(at(12))
    assert shown.kind == "native" and cat.get(shown.code).present_in(12)


def test_heard_bird_replaces_native_at_once(cfg, cat):
    sel = make_sel(cfg, cat)
    sel.decide(at(12))
    sel.observe([det(at(12, 1), "Varied Thrush", cat=cat)])
    shown = sel.decide(at(12, 1))
    assert (shown.kind, shown.code) == ("heard", "vartho")
    assert shown.heard_at == at(12, 1)


def test_low_confidence_and_non_local_are_ignored(cfg, cat):
    sel = make_sel(cfg, cat)
    sel.decide(at(12))
    sel.observe([det(at(12, 1), "Varied Thrush", 0.5, cat), Detection(at(12, 1), "Engine", "Engine", 0.99)])
    assert sel.decide(at(12, 2)) is None
    assert len(sel.rejected) == 2


def test_excluded_species_are_ignored(cfg, cat):
    sel = make_sel(cfg, cat, exclude=["Ixoreus naevius"])
    sel.decide(at(12))
    sel.observe([det(at(12, 1), "Varied Thrush", cat=cat)])
    assert sel.decide(at(12, 1)) is None


def test_most_heard_wins(cfg, cat):
    sel = make_sel(cfg, cat)
    sel.decide(at(12))
    sel.observe([det(at(12, 1), "Song Sparrow", 0.95, cat)] + [det(at(12, 2 + i), "Pacific Wren", 0.75, cat) for i in range(3)])
    assert sel.decide(at(12, 5)).code == "pacwre"


def test_hold_time_keeps_heard_bird_up(cfg, cat):
    sel = make_sel(cfg, cat, hold_minutes=10)
    sel.decide(at(12))
    sel.observe([det(at(12, 0), "Song Sparrow", cat=cat)])
    assert sel.decide(at(12, 0)).code == "sonspa"
    sel.observe([det(at(12, 3), "Pacific Wren", cat=cat), det(at(12, 4), "Pacific Wren", cat=cat)])
    assert sel.decide(at(12, 5)) is None  # still held
    sel.observe([det(at(12, 9), "Pacific Wren", cat=cat)])
    assert sel.decide(at(12, 11)).code == "pacwre"


def test_idle_falls_back_then_rotates(cfg, cat):
    sel = make_sel(cfg, cat, idle_minutes=60, fallback_rotate_minutes=180)
    sel.decide(at(10))
    sel.observe([det(at(10, 1), "Song Sparrow", cat=cat)])
    sel.decide(at(10, 1))
    assert sel.decide(at(10, 59)) is None
    fb = sel.decide(at(11, 2))
    assert fb.kind == "native" and fb.code != "sonspa"
    assert sel.decide(at(13)) is None
    nxt = sel.decide(at(14, 3))
    assert nxt.kind == "native" and nxt.code != fb.code


def test_night_holds_picture_but_owls_still_show(cfg, cat):
    sel = make_sel(cfg, cat)
    sel.decide(at(15))
    sel.observe([det(at(23, 0), "Song Sparrow", cat=cat)])
    assert sel.decide(at(23, 1)) is None  # a sparrow at night does not change the frame
    sel.observe([det(at(23, 5), "Barred Owl", cat=cat)])
    assert sel.decide(at(23, 6)).code == "brdowl"
    assert sel.decide(at(23, 59) + timedelta(hours=3)) is None  # no fallback rotation overnight


def test_fallback_prefers_birds_heard_recently(cfg, cat):
    sel = make_sel(cfg, cat)
    for i, s in enumerate(cat.species):
        if s.code != "bushti":
            sel.state.last_seen[s.code] = at(1) - timedelta(days=60)
    sel.state.last_seen["bushti"] = at(1) - timedelta(days=2)
    picks = []
    for i in range(300):
        sel.state.fallback_history.clear()
        picks.append(sel._native(at(12)).code)
    share = picks.count("bushti") / len(picks)
    assert share > 1.5 / len([s for s in cat.species if s.present_in(12)])


def test_state_round_trips_through_json(cfg, cat):
    sel = make_sel(cfg, cat)
    sel.decide(at(12))
    sel.observe([det(at(12, 1), "Song Sparrow", cat=cat)])
    sel.decide(at(12, 1))
    from birdframe.selector import State

    again = State.from_json(json.loads(json.dumps(sel.state.to_json())))
    assert again.shown == sel.state.shown and again.last_seen == sel.state.last_seen


# --- source ----------------------------------------------------------------------------------


def test_birdnetpi_source_reads_real_schema(tmp_path):
    db = tmp_path / "birds.db"
    con = sqlite3.connect(db)
    con.executescript(
        """CREATE TABLE detections (Date DATE, Time TIME, Sci_Name VARCHAR(100) NOT NULL, Com_Name VARCHAR(100) NOT NULL,
        Confidence FLOAT, Lat FLOAT, Lon FLOAT, Cutoff FLOAT, Week INT, Sens FLOAT, Overlap FLOAT, File_Name VARCHAR(100) NOT NULL);"""
    )
    rows = [
        ("2026-12-25", "07:40:00", "Ixoreus naevius", "Varied Thrush", 0.81),
        ("2026-12-25", "07:45:12", "Troglodytes pacificus", "Pacific Wren", 0.92),
    ]
    con.executemany("INSERT INTO detections VALUES (?,?,?,?,?,49.17,-123.85,0.7,52,1.0,0.0,'x.mp3')", rows)
    con.commit()
    con.close()
    got = BirdNETPiSource(db, TZ).fetch_since(at(7, 42))
    assert [(d.common, d.time) for d in got] == [("Pacific Wren", datetime(2026, 12, 25, 7, 45, 12, tzinfo=TZ))]


# --- rendering -------------------------------------------------------------------------------


def test_render_uses_only_the_six_inks(cat, tmp_path):
    sp = cat.get("chbchi")
    res = compose(sp, caption_for(sp, "heard", at(7, 42)), tmp_path)
    img = Image.open(__import__("io").BytesIO(res.device_png())).convert("RGB")
    assert img.size == (800, 480)
    assert set(img.getcolors(maxcolors=64)) and {c for _, c in img.getcolors(64)} <= set(dither.DEVICE.values())
    assert not res.real_plate


def test_real_plate_is_used_when_present(cat, tmp_path):
    Image.new("RGB", (1600, 900), (120, 160, 90)).save(tmp_path / "vartho.jpg")
    res = compose(cat.get("vartho"), caption_for(cat.get("vartho"), "native", None), tmp_path)
    assert res.real_plate


def test_pack_native_two_pixels_per_byte():
    im = Image.new("P", (4, 1))
    im.putdata([0, 1, 2, 3])  # black white yellow red
    assert dither.pack_native(im) == bytes([0x01, 0x23])


def test_caption_text():
    cat = Catalogue.load(Config().catalogue)
    cap = caption_for(cat.get("vartho"), "heard", at(7, 42))
    assert (cap.corner_top, cap.corner_bottom) == ("Heard 7:42 am", "Fri 25 Dec")
    assert caption_for(cat.get("vartho"), "native", None).corner_bottom == "Winter visitor"


# --- hub, server, simulator ------------------------------------------------------------------


def test_hub_writes_frame_files_and_serves_them(cfg, cat):
    hub = Hub(cfg, source=ListSource([det(at(12, 1), "Varied Thrush", cat=cat)]), seed=1)
    assert hub.tick(at(12))
    assert hub.tick(at(12, 2))
    fj = json.loads((hub.out / "frame.json").read_text())
    assert fj["code"] == "vartho" and fj["kind"] == "heard" and fj["id"]
    assert 0 < fj["sleep_seconds"] <= 12 * 3600

    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(hub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert json.load(urllib.request.urlopen(base + "/frame.json"))["id"] == fj["id"]
        png = urllib.request.urlopen(base + "/frame.png").read()
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert b"Varied Thrush" in urllib.request.urlopen(base + "/").read()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/firmware/../state.json")
    finally:
        srv.shutdown()


def test_hub_restores_state_after_restart(cfg, cat):
    hub = Hub(cfg, source=ListSource([det(at(12, 1), "Varied Thrush", cat=cat)]), seed=1)
    hub.tick(at(12))
    hub.tick(at(12, 2))
    again = Hub(cfg, source=ListSource([]), seed=1)
    assert again.tick(at(12, 3))  # redraws what was up
    assert again.frame.shown.code == "vartho"


def test_battery_frames_sleep_until_morning(cfg):
    hub = Hub(cfg, source=ListSource([]), seed=1)
    hub.tick(at(23))
    assert hub.sleep_seconds(at(23)) > 6 * 3600
    assert hub.sleep_seconds(at(12)) == cfg.day_check_seconds


def test_simulated_day(cfg, cat, tmp_path):
    out = tmp_path / "sim"
    changes = simulate(cfg, out, DAY, seed=2)
    kinds = {c["kind"] for c in changes}
    assert kinds == {"heard", "native"}
    assert (out / "contact-sheet.png").exists() and (out / "index.html").exists()
    assert len(synthetic_day(cfg, cat, DAY)) > 20


def test_config_file(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[selection]\nmin_confidence = 0.8\n[server]\nport = 9000\n')
    c = load(p)
    assert (c.min_confidence, c.port) == (0.8, 9000)
    p.write_text("nonsense = 1\n")
    with pytest.raises(ValueError):
        load(p)


def test_publish_firmware(tmp_path):
    import hashlib

    from birdframe.firmware import publish

    binary = tmp_path / "firmware.ota.bin"
    binary.write_bytes(b"\xe9firmware")
    m = json.loads(publish(tmp_path / "fw", binary, "0.2.0").read_text())
    ota = m["builds"][0]["ota"]
    assert m["version"] == "0.2.0" and m["builds"][0]["chipFamily"] == "ESP32-S3"
    assert ota["md5"] == hashlib.md5(b"\xe9firmware").hexdigest()
    assert (tmp_path / "fw" / ota["path"]).read_bytes() == b"\xe9firmware"
