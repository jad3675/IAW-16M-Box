"""The rig, as the things it can be told and asked."""
from dataclasses import dataclass

from . import scale
from .link import Link

# The dev board's DAC: 8 bits over the 3.3 V supply, more or less. See Rig.volts.
DAC_FULL_MV = 3300


@dataclass
class Channel:
    value: int = 0
    count: int = 0
    min_gap: int = 0
    max_gap: int = 0
    age: int = -1          # ms since the last one; -1 for never


class Rig:
    def __init__(self, port, log=lambda line: None, cancelled=lambda: False):
        self.packets = []           # (channel, value, rig's clock in ms), while the feed is on
        self.raw_chunks = []        # (rig's clock in ms, bytes) from the AiM terminal, while raw is on
        self.events = []
        self.link = Link(port, "rig", log, cancelled, self._heard)
        self.raw = {"rev": 13636, "inj": 1150, "tps": 8, "water": 135, "air": 78, "battery": 222, "advance": 16, "baro": 234, "fgstat": 0x0E}
        self.dac_points = None      # ((code, mV), (code, mV)) as measured with a meter, or None for the nominal

    def close(self):
        self.link.close()

    __enter__ = lambda self: self

    def __exit__(self, *_):
        self.close()

    def _heard(self, line):
        if line.startswith("@p "):
            try:
                c, v, ms = (int(x) for x in line.split()[1:4])
                self.packets.append((c, v, ms))
            except ValueError:
                pass
        elif line.startswith("@r "):
            try:
                _, ms, data = line.split()
                self.raw_chunks.append((int(ms), bytes.fromhex(data)))
            except ValueError:
                pass
        elif line.startswith("@ev "):
            self.events.append(line[4:].partition(" ")[2])

    # ---- asking

    def id(self):
        return self.link.ask("@id", tries=4)

    def ecu(self):
        f = self.link.ask("@ecu")
        out = {k: int(v) for k, v in f.items() if k and k not in ("last", "test", "list")}
        out["test"] = int(f["test"], 16)
        out["last"] = int(f["last"], 16)
        out["list"] = [b for b in bytes.fromhex(f["list"]) if b]
        return out

    def aim(self):
        f = self.link.ask("@aim")
        out = {"packets": int(f["packets"]), "unknown": int(f["unknown"]), "skipped": int(f["skipped"]), "age": int(f["age"])}
        for name, number in scale.AIM.items():
            out[name] = Channel(*(int(x) for x in f["c%d" % number].split("/")))
        return out

    # ---- telling

    def clear(self):
        self.packets.clear()
        self.events.clear()
        self.link.ask("@clear")

    def key(self, how):
        """ "on", "off", or "auto": on whenever the box's line is up."""
        self.link.ask("@key " + how)

    def fault(self, **what):
        """drop=2, mute=1, noise=1, tear=1, testsfail=1, testpercent=10. No arguments: everything as it should be."""
        self.link.ask("@fault " + (" ".join("%s=%d" % kv for kv in what.items()) if what else "none"))

    def feed(self, on):
        if on:
            self.packets.clear()
        self.link.ask("@feed " + ("on" if on else "off"))

    def raw_feed(self, on):
        """Every byte from the AiM terminal, good packet or not, into raw_chunks. Rig firmware 1.1 on."""
        if on:
            self.raw_chunks.clear()
        self.link.ask("@raw " + ("on" if on else "off"))

    def take_raw(self):
        chunks, self.raw_chunks = self.raw_chunks, []
        return chunks

    def set_raw(self, **raw):
        """The ECU's own numbers: rev and inj are 16-bit words, the rest bytes."""
        self.raw.update(raw)
        r = self.raw
        self.link.ask("@w rev=%d inj=%d" % (r["rev"], r["inj"]))
        self.link.ask("@v 05=%02X 06=%02X 07=%02X 08=%02X 09=%02X 0A=%02X 13=%02X" %
                      (r["advance"], r["baro"], r["air"], r["water"], r["tps"], r["battery"], r["fgstat"]))

    def set(self, rpm=None, throttle=None, water=None, air=None, battery=None, inj_ms=None, advance=None, turning=None):
        """The same in a rider's units. Returns what the box's AiM output should now read."""
        raw = {}
        if rpm is not None:
            raw["rev"] = scale.rev_word(rpm)
        if throttle is not None:
            raw["tps"] = scale.tps_raw(throttle)
        if water is not None:
            raw["water"] = scale.temp_raw(water)
        if air is not None:
            raw["air"] = scale.temp_raw(air)
        if battery is not None:
            raw["battery"] = scale.battery_raw(battery)
        if inj_ms is not None:
            raw["inj"] = scale.inj_word(inj_ms)
        if advance is not None:
            raw["advance"] = scale.advance_raw(advance)
        if turning is not None:
            raw["fgstat"] = (self.raw["fgstat"] & ~0x02) | (0x02 if turning else 0)
        self.set_raw(**raw)
        return scale.aim_expected(self.raw)

    def dac(self, one=None, two=None):
        """The two wideband outputs as DAC codes, 0 to 255."""
        parts = ["%d=%d" % (n, max(0, min(255, c))) for n, c in ((1, one), (2, two)) if c is not None]
        self.link.ask("@dac " + " ".join(parts))

    def millivolts(self, code):
        """What a DAC code should put out: by the meter if it has been measured, else the nominal."""
        if self.dac_points:
            (c1, v1), (c2, v2) = self.dac_points
            return v1 + (code - c1) * (v2 - v1) / (c2 - c1)
        return code * DAC_FULL_MV / 255

    def code_for(self, millivolts):
        if self.dac_points:
            (c1, v1), (c2, v2) = self.dac_points
            code = c1 + (millivolts - v1) * (c2 - c1) / (v2 - v1)
        else:
            code = millivolts * 255 / DAC_FULL_MV
        return max(0, min(255, round(code)))
