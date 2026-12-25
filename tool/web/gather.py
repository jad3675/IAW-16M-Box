"""Puts the firmware beside the page, with a list the page checks it against:  python gather.py [folder]

Takes the four files from tool/firmware (what build.py gathers after "pio run"), or from a folder
given, and writes firmware/ here. Not committed: it is build output."""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ("bootloader.bin", "partitions.bin", "boot_app0.bin", "firmware.bin")


def gather(source, target):
    target.mkdir(exist_ok=True)
    marker = re.search(rb"16M-BOX-FIRMWARE:([0-9]+\.[0-9]+);", (source / "firmware.bin").read_bytes())
    if not marker:
        sys.exit("That firmware.bin is not this box's firmware.")
    parts = []
    for name in NAMES:
        data = (source / name).read_bytes()
        shutil.copy(source / name, target / name)
        parts.append({"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    version = marker.group(1).decode()
    (target / "manifest.json").write_text(json.dumps({"version": version, "parts": parts}, indent=1) + "\n")
    return version


if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "firmware"
    print("firmware", gather(source, HERE / "firmware"))
