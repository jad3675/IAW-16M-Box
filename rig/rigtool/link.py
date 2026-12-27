"""A serial line that speaks in lines beginning with @, as both the rig and the box's bench mode do."""
import os
import re
import time

import serial
from serial.tools import list_ports


class LinkError(Exception):
    pass


class Cancelled(Exception):
    pass


def ports():
    """[(device, description)], USB adapters first. RIGTOOL_PORTS adds some, for an emulated board."""
    found = sorted(list_ports.comports(), key=lambda p: (p.vid is None, p.device))
    extra = [(p, "") for p in os.environ.get("RIGTOOL_PORTS", "").split(",") if p]
    return extra + [(p.device, p.description or "") for p in found]


def askable():
    """The ports worth asking what they are: USB ones. A Bluetooth COM port can hang for seconds when opened."""
    extra = [p for p in os.environ.get("RIGTOOL_PORTS", "").split(",") if p]
    return extra + [p.device for p in sorted(list_ports.comports(), key=lambda p: p.device) if p.vid is not None]


def describe(port):
    for p in list_ports.comports():
        if p.device == port:
            usb = "USB %04X:%04X" % (p.vid, p.pid) if p.vid is not None else "not USB"
            return "%s: %s, %s" % (p.device, p.description, usb)
    return "%s: not in the system's list" % port


def explain(error):
    text = str(error)
    if "PermissionError" in text or "Access is denied" in text:
        return "Another program has that port open. Close it (a serial monitor, perhaps) and try again."
    if "FileNotFoundError" in text or "could not open port" in text:
        return "That port is not there. Is it plugged in?"
    return text or type(error).__name__


def fields(text):
    """ "a=1 b=2 name=My 916" as a dict. name comes last and may hold spaces; "" keeps the whole text. """
    out = {"": text.strip()}
    m = re.search(r"(?:^| )name=(.*)$", text)
    if m:
        out["name"] = m.group(1).strip()
        text = text[:m.start()]
    for pair in text.split():
        key, eq, value = pair.partition("=")
        if eq:
            out[key] = value
    return out


class Link:
    """[who] is the word used for the far end in messages: "rig" or "box"."""

    def __init__(self, port, who, log=lambda line: None, cancelled=lambda: False, heard=None):
        self.who, self.log, self.cancelled, self.heard = who, log, cancelled, heard
        self.serial = serial.serial_for_url(port, 115200, timeout=0.05, do_not_open=True)
        # On a dev board these two are wired to reset. Leave it alone.
        self.serial.dtr = self.serial.rts = False
        try:
            self.serial.open()
        except (serial.SerialException, OSError) as e:
            raise LinkError("%s: %s" % (port, explain(e))) from e
        self.partial = b""

    def close(self):
        self.serial.close()

    __enter__ = lambda self: self

    def __exit__(self, *_):
        self.close()

    def lines(self, seconds):
        """Lines as they arrive, until [seconds] have gone by. A quiet moment gives None."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.cancelled():
                raise Cancelled()
            try:
                data = self.serial.read(max(1, self.serial.in_waiting))
            except (serial.SerialException, OSError) as e:
                raise LinkError("The %s's port has gone: %s" % (self.who, explain(e))) from e
            self.partial += data
            while b"\n" in self.partial:
                raw, self.partial = self.partial.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").strip("\r\x00 ")
                if not line:
                    continue
                if not line.startswith(("@p ", "@r ")):   # the packet and byte feeds are too much for a log
                    self.log("%s< %s" % (self.who[0], line))
                if self.heard:
                    self.heard(line)
                yield line
            if not data:
                yield None

    def listen(self, seconds):
        """Lets time pass, taking in whatever arrives."""
        for _ in self.lines(seconds):
            pass

    def ask(self, command, seconds=2.0, tries=2, answer=None):
        """Sends "@name ..." and returns the fields of the "@name" answer."""
        name = answer or command.split()[0]
        for _ in range(tries):
            try:
                self.serial.write(b"\n" + command.encode() + b"\n")
            except (serial.SerialException, OSError) as e:
                raise LinkError("The %s's port has gone: %s" % (self.who, explain(e))) from e
            self.log("%s> %s" % (self.who[0], command))
            for line in self.lines(seconds):
                if line is None:
                    continue
                at = line.find("@")
                if at < 0:
                    continue
                word, _, rest = line[at:].partition(" ")
                if word == name:
                    return fields(rest)
                if word == "@error":
                    raise LinkError("The %s said: %s" % (self.who, rest))
        raise LinkError("The %s did not answer %s." % (self.who, command))
