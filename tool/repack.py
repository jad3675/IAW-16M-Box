"""Puts a new firmware build inside an existing 16M-Box-Tool.exe without rebuilding the program:

    python repack.py dist/16M-Box-Tool.exe new.exe [firmware folder]

build.py makes the exe, and needs Windows. This needs nothing but Python, so it runs anywhere.
The exe is PyInstaller's launcher followed by an archive: each file's bytes, a table of contents,
and a closing record the launcher looks for. Every entry is copied through byte for byte except
the files under firmware/, which are replaced; the table and the closing record are written
again in the same layout (PyInstaller 6: archive/readers.py and writers.py), and the Windows
checksum in the launcher's header is brought up to date.
"""
import hashlib
import struct
import sys
import zlib
from pathlib import Path

MAGIC = b"MEI\014\013\012\013\016"
COOKIE = "!8sIIII64s"
ENTRY = "!IIIIBc"


def read(exe):
    at = exe.rfind(MAGIC)
    if at < 0:
        raise SystemExit("That is not a PyInstaller program.")
    _, length, toc_at, toc_len, pyvers, pylib = struct.unpack_from(COOKIE, exe, at)
    end = at + struct.calcsize(COOKIE)
    start = end - length
    entries, pos, stop = [], start + toc_at, start + toc_at + toc_len
    while pos < stop:
        size, offset, packed, plain, flag, code = struct.unpack_from(ENTRY, exe, pos)
        name = exe[pos + struct.calcsize(ENTRY):pos + size].rstrip(b"\0")
        entries.append((name, exe[start + offset:start + offset + packed], plain, flag, code))
        pos += size
    return exe[:start], entries, pyvers, pylib, exe[end:]


def write(launcher, entries, pyvers, pylib, tail):
    body, toc = b"", b""
    for name, data, plain, flag, code in entries:
        size = struct.calcsize(ENTRY) + len(name) + 1
        size += -size % 16
        toc += struct.pack(ENTRY + "%ds" % (size - struct.calcsize(ENTRY)), size, len(body), len(data), plain, flag, code, name)
        body += data
    length = len(body) + len(toc) + struct.calcsize(COOKIE)
    return launcher + body + toc + struct.pack(COOKIE, MAGIC, length, len(body), len(toc), pyvers, pylib) + tail


def repack(old, folder):
    launcher, entries, pyvers, pylib, tail = read(old)
    swapped, out = [], []
    for name, data, plain, flag, code in entries:
        parts = name.decode("utf-8").replace("\\", "/").split("/")
        new = folder / parts[-1]
        if parts[0] == "firmware" and len(parts) == 2 and new.exists():
            fresh = new.read_bytes()
            data, plain = (zlib.compress(fresh, 9) if flag else fresh), len(fresh)
            swapped.append(parts[-1])
        out.append((name, data, plain, flag, code))
    return stamp(write(launcher, out, pyvers, pylib, tail)), swapped


def checksum_at(exe):
    """Where a Windows program keeps its checksum: 64 bytes into the optional header."""
    pe = struct.unpack_from("<I", exe, 0x3C)[0]
    return pe + 4 + 20 + 64


def checksum(exe):
    """The Windows PE checksum: 16-bit words summed with carry, the checksum field read as zero, plus the length."""
    at = checksum_at(exe)
    data = exe[:at] + b"\0\0\0\0" + exe[at + 4:]
    data += b"\0" * (-len(data) % 2)
    total = sum(struct.unpack("<%dH" % (len(data) // 2), data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total + len(exe)


def stamp(exe):
    at = checksum_at(exe)
    return exe[:at] + struct.pack("<I", checksum(exe)) + exe[at + 4:]


def unpacked(entry):
    name, data, plain, flag, code = entry
    return zlib.decompress(data) if flag else data


if __name__ == "__main__":
    old = Path(sys.argv[1]).read_bytes()
    folder = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "firmware"
    new, swapped = repack(old, folder)
    if not swapped:
        raise SystemExit("No firmware found inside that program: nothing changed.")
    # Read the result back as the launcher would, and compare it with what went in.
    before, after = read(old), read(new)
    at = checksum_at(old)
    assert struct.unpack_from("<I", old, at)[0] == checksum(old), "the old program's checksum does not add up"
    assert before[0][:at] + before[0][at + 4:] == after[0][:at] + after[0][at + 4:], "launcher changed"
    assert before[2:] == after[2:], "closing record changed"
    assert struct.unpack_from("<I", new, at)[0] == checksum(new)
    assert len(before[1]) == len(after[1])
    for a, b in zip(before[1], after[1]):
        assert a[0] == b[0] and a[3:] == b[3:], a[0]
        leaf = a[0].decode().replace("\\", "/").split("/")[-1]
        if a[0].decode().replace("\\", "/").startswith("firmware/") and leaf in swapped:
            assert unpacked(b) == (folder / leaf).read_bytes() and b[2] == len(unpacked(b)), leaf
        else:
            assert a == b, a[0]
    Path(sys.argv[2]).write_bytes(new)
    print("%d files inside, %d replaced: %s" % (len(after[1]), len(swapped), ", ".join(swapped)))
    print("%d bytes, sha256 %s" % (len(new), hashlib.sha256(new).hexdigest()))
