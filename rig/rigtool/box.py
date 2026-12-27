"""The box's own serial port (J5), if it is plugged in as well: its version and its bench mode."""
import time

from .link import Link, LinkError


class Box:
    def __init__(self, port, log=lambda line: None, cancelled=lambda: False):
        self.link = Link(port, "box", log, cancelled)
        self.benching = False

    def close(self):
        try:
            if self.benching:
                self.bench(False)
        except Exception:
            pass                    # it leaves bench mode by itself in two minutes
        self.link.close()

    def info(self):
        return self.link.ask("@info", tries=4)

    def bench(self, on, wait=12):
        """Bench mode stops the box talking to an ECU, so it will only go in once the ECU has gone quiet."""
        if not on:
            self.link.ask("@bench off", seconds=8)
            self.benching = False
            return
        end = time.monotonic() + wait
        while True:
            said = self.link.ask("@bench on", seconds=8)[""]
            if said == "on":
                self.benching = True
                return
            if time.monotonic() > end:
                raise LinkError("The box will not go into bench mode: " + said)
            self.link.listen(1.0)

    def aim_pattern(self, on):
        """In bench mode: the AiM output carries a fixed set of readings, with no ECU needed. Firmware 0.10 on."""
        self.link.ask("@aim on" if on else "@aim off")

    def adc(self):
        f = self.link.ask("@adc")
        return f["found"] == "1", int(f["mv1"]), int(f["mv2"])
