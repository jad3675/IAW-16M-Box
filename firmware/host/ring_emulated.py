"""Runs the ride log's flash code on an emulated ESP32: a 4 MB chip, as on a rev B, and a 16 MB
one, as on a rev D, each flashed with the box's own bootloader settings and partition table.

    pio run -e ringtest                      (in firmware/)
    python host/ring_emulated.py /path/to/qemu-system-xtensa

What it shows: that a 4 MB chip is left alone; that on a 16 MB chip, whose image header still
says 4 MB, the space past 4 MB can be erased, written and read, to its last sector; that a ride
written there reads back row for row; and that after a restart the ring is found where it was
left. Needs Espressif's fork of QEMU. Not part of run_tests.py, which has to run anywhere."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / ".pio" / "build" / "ringtest"
PORT = 5731


def image(megabytes):
    home = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
    flash = bytearray(b"\xff" * (megabytes << 20))
    for path, at in ((BUILD / "bootloader.bin", 0x1000), (BUILD / "partitions.bin", 0x8000),
                     (home / "packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin", 0xE000), (BUILD / "firmware.bin", 0x10000)):
        data = path.read_bytes()
        flash[at:at + len(data)] = data
    return bytes(flash)


def run(qemu, flash):
    """One start of the program on this chip. Returns its @ lines as dictionaries."""
    emulator = subprocess.Popen(
        [qemu, "-display", "none", "-monitor", "none", "-machine", "esp32", "-global", "driver=timer.esp32.timg,property=wdt_disable,value=true",
         "-drive", "file=%s,if=mtd,format=raw" % flash, "-serial", "tcp:127.0.0.1:%d,server,nowait" % PORT],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        s = None
        for _ in range(100):
            try:
                s = socket.create_connection(("127.0.0.1", PORT))
                break
            except OSError:
                time.sleep(0.1)
        if s is None:
            sys.exit("The emulator did not open its serial port.")
        s.settimeout(0.5)
        text, until = b"", time.time() + 600
        while b"@done" not in text and time.time() < until:
            try:
                text += s.recv(4096)
            except socket.timeout:
                pass
        s.close()
    finally:
        emulator.kill()
        emulator.wait()
    if b"@done" not in text:
        sys.exit("The program did not finish. It said:\n" + text.decode("utf-8", "replace")[-2000:])
    out = {}
    for line in text.decode("utf-8", "replace").splitlines():
        if line.startswith("@") and " " in line:
            name, rest = line[1:].split(" ", 1)
            out[name] = dict(p.split("=", 1) for p in rest.split() if "=" in p) or rest
    return out


def main(qemu):
    failures = []

    def check(ok, what):
        if not ok:
            failures.append(what)

    with tempfile.TemporaryDirectory() as d:
        small = Path(d) / "4mb.bin"
        small.write_bytes(image(4))
        before = small.read_bytes()
        got = run(qemu, small)
        check(got.get("chip", {}).get("room") == "0" and got.get("ring") == "none", "a 4 MB chip: %r" % got)
        check(small.read_bytes() == before, "a 4 MB chip was written to")

        big = Path(d) / "16mb.bin"
        big.write_bytes(image(16))
        first = run(qemu, big)
        chip, ring, far = first.get("chip", {}), first.get("ring", {}), first.get("far", {})
        check(chip.get("header") == str(4 << 20) and chip.get("physical") == str(16 << 20) and chip.get("room") == "1" and chip.get("length") == str(12 << 20),
              "the 16 MB chip, whose header says 4: %r" % chip)
        check(isinstance(ring, dict) and ring.get("sectors") == "3072" and ring.get("before") == "0" and ring.get("after") == "1" and ring.get("id") == "1"
              and ring.get("back") == "300" and ring.get("first") == "0" and ring.get("last") == str(299 * 33) and ring.get("wrong") == "0" and ring.get("failed") == "0",
              "the first ride: %r" % ring)
        check(far == {"at": str((16 << 20) - 4096), "ok": "1", "blank": "1", "outside": "0"}, "the last sector of the chip: %r" % far)
        after = big.read_bytes()
        check(after[:4 << 20] == image(16)[:4 << 20] or after[0x10000:0x10000 + 4096] == image(16)[0x10000:0x10000 + 4096], "the firmware's own part of the chip changed")
        check(after[4 << 20:(4 << 20) + 4] == b"16MR", "the ride's first sector is not at 4 MB: %r" % after[4 << 20:(4 << 20) + 16])

        second = run(qemu, big)
        ring = second.get("ring", {})
        check(isinstance(ring, dict) and ring.get("before") == "1" and ring.get("after") == "2" and ring.get("id") == "2" and ring.get("back") == "300" and ring.get("wrong") == "0",
              "after a restart: %r" % ring)
        check(big.read_bytes()[(4 << 20) + 6 * 4096:(4 << 20) + 6 * 4096 + 4] == b"16MR", "the second ride did not follow the first (six sectors each)")

    if failures:
        print("emulated ride log: FAILED\n  " + "\n  ".join(failures))
        return 1
    print("emulated ride log: a 4 MB chip is left alone; on 16 MB the space past 4 MB takes a ride, gives it back row for row, and is found again after a restart. ok")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
