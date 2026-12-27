"""The rig's real firmware, as built for the ESP32, run in Espressif's QEMU and spoken to on all
three of its serial ports. This is the one test of src/main.cpp itself: that it starts, that the
right port is the K line and the right one the AiM input, and that it answers in time. An emulator
has no pins, so the transistor, the dividers, the L input and the DAC are not in it.

    pio run -d rig/firmware
    python rig/firmware/host/emulated.py /path/to/qemu-system-xtensa

Needs Espressif's fork of QEMU (github.com/espressif/qemu, the xtensa build). Not part of
run_tests.py, since few machines have it.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent / ".pio" / "build" / "rig"
PORTS = (5721, 5722, 5723)          # the control line, K, AiM


def image():
    """The four files where a flashed chip has them."""
    home = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
    flash = bytearray(b"\xff" * (4 << 20))
    for path, at in ((BUILD / "bootloader.bin", 0x1000), (BUILD / "partitions.bin", 0x8000),
                     (home / "packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin", 0xE000), (BUILD / "firmware.bin", 0x10000)):
        data = path.read_bytes()
        flash[at:at + len(data)] = data
    return bytes(flash)


def connect(port):
    for _ in range(50):
        try:
            s = socket.create_connection(("127.0.0.1", port))
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(0.05)
            return s
        except OSError:
            time.sleep(0.2)
    raise SystemExit("the emulator did not open port %d" % port)


def read(s, seconds, enough=None):
    out, end = b"", time.time() + seconds
    while time.time() < end and not (enough and enough(out)):
        try:
            out += s.recv(4096)
        except OSError:
            pass
    return out


def main(qemu):
    with tempfile.TemporaryDirectory() as d:
        flash = Path(d) / "flash.bin"
        flash.write_bytes(image())
        emulator = subprocess.Popen(
            [qemu, "-display", "none", "-monitor", "none", "-machine", "esp32", "-global", "driver=timer.esp32.timg,property=wdt_disable,value=true",
             "-drive", "file=%s,if=mtd,format=raw" % flash] + sum((["-serial", "tcp:127.0.0.1:%d,server,nowait" % p] for p in PORTS), []),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            control, k, aim = (connect(p) for p in PORTS)
            k.settimeout(0.002)                                  # its bytes are sent back as an echo, which must not be late

            def ask(command):
                control.sendall(b"\n" + command.encode() + b"\n")
                name = command.split()[0].encode()
                text = read(control, 2.0, lambda got: any(line.startswith(name) or line.startswith(b"@error") for line in got.split(b"\r\n")[:-1]))
                for line in text.split(b"\r\n"):
                    if line.startswith(name) or line.startswith(b"@error"):
                        return line.decode()
                raise SystemExit("no answer to %s: %r" % (command, text))

            def fields(line):
                return dict(pair.split("=", 1) for pair in line.split()[1:] if "=" in pair)

            started = read(control, 8.0, lambda got: b"16M test rig, firmware" in got and got.endswith(b"\n"))
            assert b"16M test rig, firmware 1.1" in started, started[-200:]
            # Just after it starts, the emulated chip sometimes holds a command back until more
            # characters follow. Three that do no harm, then on with it.
            for _ in range(3):
                control.sendall(b"\n@id\n")
                read(control, 0.4)
            assert ask("@id").startswith("@id rig=1.1 "), ask("@id")
            assert ask("@nonsense") == "@error unknown"
            assert fields(ask("@lines"))["k"] == "0"            # no pin to read: tell it the line is up
            ask("@line up")
            time.sleep(0.2)
            read(k, 0.1)

            # the announcement, on the K port, 300 ms after the key and 12 ms apart
            began = time.time()
            ask("@key on")
            wake = b""
            while len(wake) < 6 and time.time() - began < 3:
                got = read(k, 0.004)
                k.sendall(got)                                   # the one wire: it hears itself
                wake += got
            took = time.time() - began
            assert wake == bytes([0x55, 0xB0, 0x80, 0x80, 0x80, 0x85]), wake.hex(" ")
            assert 0.25 < took < 0.6, took

            # the handshake, then requests answered from the table within a tick or so
            time.sleep(0.3)
            for b in (0x0F, 0xAA, 0xCC):
                k.sendall(bytes([b]))
                time.sleep(0.108)
            time.sleep(0.2)
            e = fields(ask("@ecu"))
            assert (e["diag"], e["hs"], e["speed"], e["noecho"]) == ("1", "1", "7812", "0"), e
            assert 100 <= int(e["g1"]) <= 116 and 100 <= int(e["g2"]) <= 116, e
            slowest = 0
            for code, want in ((0x0A, 222), (0x08, 135), (0x01, 13636 >> 8), (0x02, 13636 & 255), (0x09, 8)):
                began = time.time()
                k.sendall(bytes([code]))
                reply = read(k, 0.5, lambda got: len(got) >= 1)
                slowest = max(slowest, time.time() - began)
                k.sendall(reply)
                assert reply == bytes([want]), "%02X: %s" % (code, reply.hex())
            assert slowest < 0.03, "a reply took %.0f ms" % (slowest * 1000)
            k.sendall(bytes([0x8E]))                             # must be counted, never answered
            assert read(k, 0.2) == b""
            assert fields(ask("@ecu"))["forbidden"] == "1"

            # packets in at the AiM port come out decoded
            def packet(channel, value):
                body = [channel, 0xA3, value >> 8, value & 255]
                return bytes(body + [sum(body) & 255])
            for i in range(5):
                aim.sendall(packet(1, 3000 + i) + packet(45, 123))
                time.sleep(0.1)
            a = fields(ask("@aim"))
            assert (a["packets"], a["unknown"], a["skipped"]) == ("10", "0", "0"), a
            assert a["c1"].startswith("3004/5/") and a["c45"].startswith("123/5/"), a

            # and the bytes themselves, rubbish included
            assert ask("@raw on") == "@raw on"
            read(control, 0.2)
            aim.sendall(b"\x55" + packet(17, 1800))
            line = read(control, 1.0, lambda got: b"@r " in got and got.endswith(b"\r\n")).decode()
            assert line.split()[0] == "@r" and line.split()[2] == "5511A30708C3", line
            assert ask("@raw off") == "@raw off"

            assert ask("@dac 1=120 2=60") == "@dac 1=120 2=60"
            print("emulated rig: starts, announces in %.0f ms, takes the handshake, answers within %.0f ms, decodes AiM. ok" % (took * 1000, slowest * 1000))
        finally:
            emulator.terminate()
            emulator.wait()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
