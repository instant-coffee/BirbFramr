"""A small web server on the hub. The frame polls /frame.json and downloads /frame.png.

Endpoints:
  /             status page with the current picture and recent detections
  /frame.json   what is showing, its id, and how long a battery frame may sleep
  /frame.png    the picture in pure ink colours, ready for the panel (800 x 480)
  /preview.png  the same picture in colours close to how the panel looks
  /firmware/*   firmware files and the update manifest, for over-the-air updates
  /health       "ok"
"""

from __future__ import annotations

import html
import json
import logging
import mimetypes
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .hub import Hub

log = logging.getLogger("birdframe")


def _page(hub: Hub) -> str:
    fj = hub.frame_json()
    sel = hub.selector
    rows = []
    for t, code, conf in reversed(sel.state.recent[-15:]):
        rows.append(f"<tr><td>{t:%H:%M:%S}</td><td>{html.escape(hub.catalogue.get(code).common)}</td><td>{conf:.2f}</td><td>shown</td></tr>")
    for det, why in reversed(sel.rejected[-15:]):
        rows.append(
            f"<tr class=q><td>{det.time:%H:%M:%S}</td><td>{html.escape(det.common)}</td>"
            f"<td>{det.confidence:.2f}</td><td>{html.escape(why)}</td></tr>"
        )
    error = f"<p class=err>BirdNET: {html.escape(hub.last_error)}</p>" if hub.last_error else ""
    plate_note = "" if fj.get("real_plate", True) else "<p class=q>No plate yet for this bird; showing a placeholder.</p>"
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Bird frame hub</title>
<style>body{{font:16px/1.4 Georgia,serif;margin:24px auto;max-width:860px;padding:0 16px;background:#faf8f2;color:#222}}
img{{width:100%;max-width:800px;border:1px solid #ccc}}table{{border-collapse:collapse;width:100%}}
td{{padding:4px 8px;border-bottom:1px solid #e4e0d4}}.q{{color:#888}}.err{{color:#a22}}</style>
<h1>Bird frame hub</h1>
<p>Showing <b>{html.escape(fj.get('common') or '-')}</b> ({fj.get('kind') or '-'}) since {html.escape(str(fj.get('since') or '-'))}.
Battery frames are told to check again in {fj.get('sleep_seconds')} s.</p>
{error}{plate_note}
<img src="/preview.png?v={fj.get('id')}" alt="Current picture, as the panel will show it">
<h2>Recent detections</h2><table>{''.join(rows) or '<tr><td>None yet</td></tr>'}</table>
<p class=q>Updated {datetime.now(hub.tz):%Y-%m-%d %H:%M:%S}. <a href="/frame.json">frame.json</a></p>"""


def make_handler(hub: Hub):
    out_dir = hub.out
    fw_dir = hub.cfg.path("firmware_dir")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _file(self, path: Path) -> None:
            if not path.is_file():
                self._send(404, b"not found\n", "text/plain")
                return
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self._send(200, path.read_bytes(), ctype)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/":
                self._send(200, _page(hub).encode(), "text/html; charset=utf-8")
            elif path == "/health":
                self._send(200, b"ok\n", "text/plain")
            elif path == "/frame.json":
                self._send(200, json.dumps(hub.frame_json()).encode(), "application/json")
            elif path in ("/frame.png", "/preview.png"):
                self._file(out_dir / path.lstrip("/"))
            elif path.startswith("/firmware/"):
                name = path[len("/firmware/"):]
                target = (fw_dir / name).resolve()
                if fw_dir.resolve() not in target.parents:
                    self._send(404, b"not found\n", "text/plain")
                    return
                self._file(target)
            else:
                self._send(404, b"not found\n", "text/plain")

        do_HEAD = do_GET  # noqa: N815

        def log_message(self, fmt: str, *args) -> None:
            log.debug("%s %s", self.address_string(), fmt % args)

    return Handler


def serve(hub: Hub) -> None:
    lock = threading.Lock()

    def loop() -> None:
        while True:
            with lock:
                try:
                    hub.tick()
                except Exception:
                    log.exception("Tick failed")
            time.sleep(hub.cfg.tick_seconds)

    hub.tick()
    threading.Thread(target=loop, daemon=True).start()
    server = ThreadingHTTPServer((hub.cfg.host, hub.cfg.port), make_handler(hub))
    log.info("Serving on http://%s:%d", hub.cfg.host, hub.cfg.port)
    server.serve_forever()
