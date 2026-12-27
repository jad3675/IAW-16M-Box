"""AiM's serial protocol for ECUs, as AiM publishes it, and a reader for a stream of its bytes.

From "AiM Sequential CAN+UART protocol", the PROT_UART part: RS-232, 19200 baud, 8 data bits, no
parity, 1 stop bit. Five-byte packets: channel number, A3h, value high, value low, and the sum of
those four (its low eight bits). https://support.aimshop.com/downloads/ecu/aim/AiM_SequentialCAN+UART.pdf
"""
from dataclasses import dataclass, field

HEADER = 0xA3


@dataclass(frozen=True)
class Spec:
    name: str
    hz: int
    unit: str
    scale: float = 1.0
    offset: float = 0.0
    places: int = 0

    def words(self, value):
        """A raw value as AiM's table turns it into a reading."""
        return ("%.*f %s" % (self.places, value * self.scale + self.offset, self.unit)).strip()


# Every channel in AiM's table. The box sends six of them.
CHANNELS = {
    1: Spec("RPM", 10, "rpm"),
    5: Spec("Wheel speed", 10, "km/h", 0.1, 0, 1),
    9: Spec("Oil pressure", 5, "bar", 0.001, 0, 3),
    13: Spec("Oil temperature", 2, "C", 0.1, -100, 1),
    17: Spec("Engine coolant temperature", 2, "C", 0.1, -100, 1),
    21: Spec("Fuel pressure", 5, "bar", 0.001, 0, 3),
    33: Spec("Battery supply", 5, "V", 0.01, 0, 2),
    45: Spec("Throttle angle", 10, "deg", 0.1, 0, 1),
    69: Spec("Manifold air pressure", 10, "mbar"),
    97: Spec("Intake air temperature", 2, "C", 0.1, -100, 1),
    101: Spec("Exhaust gas temperature", 2, "C", 0.1, -100, 1),
    105: Spec("Lambda value", 10, "lambda", 0.001, 0, 3),
    109: Spec("Fuel temperature", 2, "C", 0.1, -100, 1),
    113: Spec("Engaged gear", 5, "(gear code)"),
    125: Spec("Errors", 2, "(flags)"),
}


def packet(channel, value):
    body = [channel & 255, HEADER, value >> 8 & 255, value & 255]
    return bytes(body + [sum(body) & 255])


class Reader:
    """Feed it bytes as they come. It gives back what they were: ("packet", five bytes) for each
    good packet, and ("junk", bytes) for whatever lay between and belonged to none."""

    def __init__(self):
        self.window = b""

    def feed(self, data):
        out, junk = [], b""
        self.window += bytes(data)
        while len(self.window) >= 5:
            w = self.window[:5]
            if w[1] == HEADER and sum(w[:4]) & 255 == w[4]:
                if junk:
                    out.append(("junk", junk))
                    junk = b""
                out.append(("packet", w))
                self.window = self.window[5:]
            else:
                junk += self.window[:1]
                self.window = self.window[1:]
        if junk:
            out.append(("junk", junk))
        return out


@dataclass
class Seen:
    channel: int
    count: int = 0
    first_ms: int = 0
    last_ms: int = 0
    last: bytes = b""
    value: int = 0

    @property
    def hz(self):
        """Packets a second over the time this channel has been watched, once there is enough to say."""
        span = self.last_ms - self.first_ms
        return (self.count - 1) * 1000 / span if self.count > 2 and span >= 1500 else None


@dataclass
class Monitor:
    """Keeps count of a stream and says how each channel stands against AiM's table."""
    reader: Reader = field(default_factory=Reader)
    seen: dict = field(default_factory=dict)
    packets: int = 0
    junk: int = 0

    def feed(self, data, ms):
        """Returns the same list as Reader.feed, for showing."""
        found = self.reader.feed(data)
        for kind, some in found:
            if kind == "junk":
                self.junk += len(some)
                continue
            self.packets += 1
            c = self.seen.setdefault(some[0], Seen(some[0], first_ms=ms))
            c.count += 1
            c.last_ms, c.last, c.value = ms, some, some[2] << 8 | some[3]
        return found

    def verdict(self, channel):
        """(good, words) for a channel that has been seen."""
        c, spec = self.seen[channel], CHANNELS.get(channel)
        if not spec:
            return False, "not a channel in AiM's table"
        hz = c.hz
        if hz is None:
            return True, "in AiM's table; rate not known yet"
        if abs(hz - spec.hz) > spec.hz * 0.15:
            return False, "arrives %.1f times a second, AiM's table says %d" % (hz, spec.hz)
        return True, "as AiM's table has it"

    def rows(self):
        """One row a channel, AiM's whole table in order and then anything that is not in it:
        (channel, name, last packet as hex, reading, rate seen, AiM's rate, good or None if not sent, words)."""
        out = []
        for channel in list(CHANNELS) + sorted(set(self.seen) - set(CHANNELS)):
            spec, c = CHANNELS.get(channel), self.seen.get(channel)
            name = spec.name if spec else "?"
            if not c:
                out.append((channel, name, "", "", "", "%d Hz" % spec.hz, None, "the box does not send this one"))
                continue
            good, words = self.verdict(channel)
            out.append((channel, name, c.last.hex(" ").upper(), spec.words(c.value) if spec else str(c.value),
                        "%.1f Hz" % c.hz if c.hz is not None else "", "%d Hz" % spec.hz if spec else "", good, words))
        return out

    def summary(self):
        bad = [str(ch) for ch in self.seen if not self.verdict(ch)[0]]
        if not self.packets:
            return "Nothing has arrived." + (" %d bytes that are not packets." % self.junk if self.junk else "")
        return "%d packets on %d channels, %s. %s" % (
            self.packets, len(self.seen), "%d bytes that belong to no packet" % self.junk if self.junk else "every byte part of a good packet",
            "Channels not as AiM's table: " + ", ".join(bad) + "." if bad else "All of it as AiM's table has it.")


def explain(some):
    """A good packet in words: "01 A3 0B B8 67   RPM 3000 rpm"."""
    spec, value = CHANNELS.get(some[0]), some[2] << 8 | some[3]
    return "%s   %s" % (some.hex(" ").upper(), "%s: %s" % (spec.name, spec.words(value)) if spec else "channel %d, not in AiM's table: %d" % (some[0], value))
