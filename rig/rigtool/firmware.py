"""Finds the rig's firmware packed with this program, and reads its version."""
import re
import sys
from pathlib import Path

LAYOUT = {"bootloader.bin": 0x1000, "partitions.bin": 0x8000, "boot_app0.bin": 0xE000, "firmware.bin": 0x10000}
MARKER = re.compile(rb"16M-RIG-FIRMWARE:(\d+\.\d+);")


class NotFirmware(Exception):
    pass


def bundle_dir():
    """The files packed into the exe, or beside the source once build.py has put them there."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "firmware-built"


class Firmware:
    """Everything to write to a dev board, as [(address, bytes)]."""

    def __init__(self):
        folder = bundle_dir()
        missing = [n for n in LAYOUT if not (folder / n).exists()]
        if missing:
            raise NotFirmware("No rig firmware packed with this program (%s). Run build.py first." % ", ".join(missing))
        self.parts = [(address, (folder / name).read_bytes()) for name, address in LAYOUT.items()]
        found = MARKER.search(self.parts[-1][1])
        if not found:
            raise NotFirmware("The packed firmware is not the rig's.")
        self.version = found.group(1).decode()
        self.size = sum(len(d) for _, d in self.parts)
