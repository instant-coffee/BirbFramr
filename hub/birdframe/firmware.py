"""Publish a firmware build so the frame can update itself over Wi-Fi.

ESPHome's http_request update component reads /firmware/manifest.json, compares its `version` with
the version built into the frame, and installs the file at `path` when they differ (so publishing an
older version rolls back). The md5 lets the frame reject a damaged download.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path


def publish(firmware_dir: Path, binary: Path, version: str, summary: str = "") -> Path:
    if not binary.is_file():
        raise FileNotFoundError(binary)
    firmware_dir.mkdir(parents=True, exist_ok=True)
    name = f"birdframe-{version}.ota.bin"
    shutil.copyfile(binary, firmware_dir / name)
    manifest = {
        "name": "Bird Frame",
        "version": version,
        "builds": [
            {
                "chipFamily": "ESP32-S3",
                "ota": {
                    "path": name,  # relative to the manifest URL
                    "md5": hashlib.md5((firmware_dir / name).read_bytes()).hexdigest(),
                    "summary": summary or f"Bird Frame {version}",
                },
            }
        ],
    }
    path = firmware_dir / "manifest.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=1))
    os.replace(tmp, path)
    return path
