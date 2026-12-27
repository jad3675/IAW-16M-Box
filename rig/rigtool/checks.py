"""The test itself: each check sets the rig up as an ECU that behaves or misbehaves in one way, and
looks at what the box does about it, on the diagnostic line and in its AiM output. What a check
needs a person for goes through an Operator, which the window and the command line each provide."""
import time
from dataclasses import dataclass, field
from datetime import datetime

from . import scale, settings
from .link import LinkError

PASS, FAIL, SKIP, NOT_RUN = "pass", "FAIL", "skipped", "not run"

FIND_SECONDS = 16        # the box's longest way round to finding an ECU is about nine
TEAR_A, TEAR_B = 5000, 3750          # engine speed words: 3000 and 4000 rpm


@dataclass
class Result:
    title: str
    outcome: str
    detail: str = ""
    at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    work: str               # a method of Bench
    person: bool = False    # needs somebody at the bench
    box: bool = False       # needs the box's own serial port as well


FIRST = Check("rig", "Rig answers", "alive")
CHECKS = [
    FIRST,
    Check("box", "Box answers on its own port", "box_info", box=True),
    Check("line", "K line resting high", "line"),
    Check("find", "Box finds the ECU", "find"),
    Check("l", "L wire carries the handshake", "l_wire"),
    Check("talk", "Only allowed bytes, in step with the ECU", "talk"),
    Check("aim", "AiM stream well formed", "aim_form"),
    Check("values", "ECU values reach the logger", "values"),
    Check("tear", "Engine speed never read in two halves", "tear"),
    Check("drops", "Missing replies ridden out", "drops"),
    Check("lost", "Silent ECU noticed and found again", "lost"),
    Check("key", "Key off and on", "key_cycle"),
    Check("noise", "Dead line not taken for an ECU", "noise"),
    Check("lambda", "Wideband 1 reaches the logger", "lambda_live"),
    Check("volts", "Wideband inputs read true", "wideband_volts", box=True),
    Check("aimout", "AiM output, test pattern", "aim_pattern", box=True),
    Check("cold", "Box and ECU powered together", "cold_start", person=True),
    Check("phone", "A test from the phone reaches the ECU", "phone_test", person=True),
]

# rpm, throttle in degrees, water and air in C, battery in volts
VECTORS = [
    ("idling", dict(rpm=1100, throttle=0, water=80, air=23, battery=13.9)),
    ("mid range", dict(rpm=6000, throttle=35, water=95, air=30, battery=14.2)),
    ("flat out", dict(rpm=11000, throttle=85, water=110, air=45, battery=15.0)),
    ("stopped, cold", dict(rpm=0, throttle=0, water=-10, air=-5, battery=11.5)),
]


class Operator:
    """What a check may ask of whoever is at the bench."""

    def watch(self, title, text, look, every=0.3):
        """Shows [text] and keeps calling look(), which returns (done, words to show), until it is
        done. True then; None if the person skips it."""
        raise NotImplementedError


class Bench:
    def __init__(self, rig, operator, box=None, expected=None):
        self.rig, self.operator, self.box, self.expected = rig, operator, box, expected
        self.info, self.box_info_ = {}, {}

    # ------------------------------------------------------------ helpers

    def wait(self, seconds):
        self.rig.link.listen(seconds)
        if self.box:
            self.box.link.listen(0.01)

    def until(self, look, seconds, every=0.25):
        """Calls look() until it returns something true. (that, seconds it took), or (None, seconds)."""
        began = time.monotonic()
        while True:
            got = look()
            took = time.monotonic() - began
            if got or took >= seconds:
                return got or None, took
            self.wait(every)

    def polling(self):
        """The ECU's count of requests, if the box is asking it things right now."""
        a = self.rig.ecu()
        if not a["diag"]:
            return None
        self.wait(0.3)
        b = self.rig.ecu()
        return b if b["diag"] and b["req"] - a["req"] >= 20 else None

    def normal(self):
        """The rig as a well-behaved ECU with the key on and the box talking to it. None, or why not."""
        self.rig.fault()
        self.rig.feed(False)
        self.rig.set(turning=True, **VECTORS[0][1])
        if not self.rig.ecu()["key"]:
            self.rig.key("on")
        found, _ = self.until(self.polling, FIND_SECONDS)
        return None if found else "the box is not talking to the ECU, so this could not be tried"

    def stream_stopped(self):
        a = self.rig.aim()
        return a["packets"] > 0 and a["age"] > 1500

    def stream_running(self):
        a = self.rig.aim()
        return 0 <= a["age"] < 400

    # ------------------------------------------------------------ the checks

    def alive(self):
        i = self.info = self.rig.id()
        self.rig.dac_points = settings.dac_points(settings.load(), i["mac"])       # its outputs as a meter read them, if ever
        said = "rig firmware %s, MAC %s, K through %s, AiM %s" % (
            i["rig"], i["mac"], "a line driver chip" if i["k"] == "chip" else "a transistor",
            "through an RS-232 chip" if i["aim"] == "chip" else "straight from RS-232")
        if self.expected and i["rig"] != self.expected:
            return FAIL, said + ". This program carries %s: flash the rig first." % self.expected
        return PASS, said

    def box_info(self):
        i = self.box_info_ = self.box.info()
        return PASS, "box firmware %s, MAC %s, \"%s\"%s" % (i["version"], i["mac"], i.get("name", "?"), "" if i["setup"] == "1" else ", not set up")

    def line(self):
        self.rig.key("off")
        self.rig.fault()
        up, _ = self.until(lambda: self.rig.ecu()["line"], 1.5)
        if up:
            return PASS, "the rig sees K pulled up"
        pins = self.rig.link.ask("@lines")
        return FAIL, ("K reads low at the rig (pin %s). Is the box on 12 V, its K terminal wired to the rig, and the two grounds joined? "
                      "With a transistor, a pin that rests high at the base holds the line down." % pins["k"])

    def find(self):
        self.rig.fault()
        self.rig.set(turning=True, **VECTORS[0][1])
        self.rig.key("off")
        self.wait(0.5)
        if not self.rig.ecu()["line"]:
            return SKIP, "the rig is not on the box's K line"
        self.rig.clear()
        self.rig.key("on")
        found, took = self.until(self.polling, FIND_SECONDS)
        e = self.rig.ecu()
        if e["wakes"] and e["echo"] == 0:
            return FAIL, ("the rig cannot hear its own bytes on K (%d sent, none came back). The transistor is not pulling the line "
                          "down, or the divider to the receive pin is not there." % e["noecho"])
        if not found:
            if e["hsbad"]:
                return FAIL, "the ECU refused the box's handshake %d times; the last gaps were %d and %d ms (85 to 131 allowed)" % (e["hsbad"], e["g1"], e["g2"])
            if e["hs"]:
                return FAIL, "the handshake was taken, but the box then asked for next to nothing (%d requests)" % e["req"]
            return FAIL, "nothing the ECU understands came from the box in %d s. Is the box running, and is it the K terminal?" % took
        gaps = "handshake gaps %d and %d ms (85 to 131 allowed)" % (e["g1"], e["g2"]) if e["hs"] else "no handshake needed"
        if e["hs"] and not (85 <= e["g1"] <= 131 and 85 <= e["g2"] <= 131):
            return FAIL, gaps
        return PASS, "found in %.1f s, %s" % (took, gaps)

    def l_wire(self):
        e = self.rig.ecu()
        if not e["hs"]:
            # the ECU was already in diagnostic mode when the box found it: make the box start from the beginning
            self.rig.fault()
            self.rig.key("off")
            self.wait(1.5)
            self.rig.key("on")
            self.until(lambda: self.rig.ecu()["hs"], FIND_SECONDS)
            e = self.rig.ecu()
            if not e["hs"]:
                return SKIP, "no handshake has gone by to count"
        if e["ledges"] == 6:
            return PASS, "the last two handshake bytes made their 6 falling edges on L"
        if e["ledges"] == 0:
            return FAIL, "nothing on L during the handshake. Not wired to the rig, JP4 cut, or the L driver is not working."
        return FAIL, "%d falling edges on L during the handshake, where AAh and CCh make 6" % e["ledges"]

    def talk(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.rig.clear()
        self.wait(5.0)
        e = self.rig.ecu()
        said = "%d requests in 5 s, %.2f ms apart on average (the ECU's tick is 4.10), longest %.1f ms" % (e["req"], e["period"] / 1000, e["periodmax"] / 1000)
        if e["forbidden"]:
            return FAIL, "8Eh or 8Fh went out on the line %d times. Those reset the ECU. " % e["forbidden"] + said
        if e["strange"]:
            return FAIL, "%d bytes an ECU has no use for, the last %02Xh. " % (e["strange"], e["last"]) + said
        if not 3900 <= e["period"] <= 4500:
            return FAIL, "out of step with the ECU: " + said
        return PASS, said + ("; %d asked above 30h, which a stock chip does not answer" % e["beyond"] if e["beyond"] else "")

    def aim_form(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.wait(1.0)
        self.rig.clear()
        self.wait(5.0)
        a = self.rig.aim()
        if a["packets"] == 0:
            pins = self.rig.link.ask("@lines")
            return FAIL, ("nothing from the AiM terminal in 5 s (the rig's pin reads %s). Check the wire, and that the rig is set for "
                          "how it is wired: straight from RS-232 or through a chip (Wiring in the window, or \"wiring\" on the command line)." % pins["aim"])
        wrong, rates = self.stream_faults(a)
        if wrong:
            return FAIL, "; ".join(wrong)
        return PASS, "%d packets in 5 s, every sum good: %s%s" % (a["packets"], ", ".join(rates), ", lambda %d" % a["lambda"].count if a["lambda"].count else "")

    @staticmethod
    def stream_faults(a, with_lambda=False):
        """What is wrong with five seconds of the stream, and how many of each channel came."""
        wrong, rates = [], []
        if a["skipped"]:
            wrong.append("%d bytes that belonged to no packet" % a["skipped"])
        if a["unknown"]:
            wrong.append("%d packets on channels AiM does not list" % a["unknown"])
        for name, per_second in (("rpm", 10), ("throttle", 10), ("battery", 5), ("water", 2), ("air", 2)) + ((("lambda", 10),) if with_lambda else ()):
            c, period = a[name], 1000 // per_second
            rates.append("%s %d" % (name, c.count))
            if abs(c.count - per_second * 5) > 2 or c.min_gap < period - 25 or c.max_gap > period + 25:
                wrong.append("%s: %d in 5 s, %d to %d ms apart (should be %d, %d ms apart)" % (name, c.count, c.min_gap, c.max_gap, per_second * 5, period))
        return wrong, rates

    def values(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.wait(0.6)
        if not self.stream_running():
            return SKIP, "no AiM stream to read them from"
        wrong, checked = [], 0
        for name, vector in VECTORS:
            expected = self.rig.set(turning=vector["rpm"] > 0, **vector)
            self.wait(2.0)                      # the temperatures go out twice a second, and the box reads them in turn
            a = self.rig.aim()
            if not 0 <= a["age"] < 400:
                return FAIL, "the AiM stream stopped while the ECU was %s" % name
            for channel, want in expected.items():
                checked += 1
                if a[channel].value != want:
                    wrong.append("%s, %s: logger reads %s, ECU says %s" % (name, channel, scale.aim_words(channel, a[channel].value), scale.aim_words(channel, want)))
        self.rig.set(turning=True, **VECTORS[0][1])
        if wrong:
            return FAIL, "; ".join(wrong)
        return PASS, "%d values over %d states of the engine, each exactly as the ECU gave it" % (checked, len(VECTORS))

    def tear(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.rig.clear()
        self.rig.set_raw(rev=TEAR_A)
        self.rig.fault(tear=1, a=TEAR_A, b=TEAR_B, every=5)
        self.rig.feed(True)
        self.wait(10.0)
        self.rig.feed(False)
        self.rig.fault()
        e = self.rig.ecu()
        seen = [v for c, v, _ in self.rig.packets if c == scale.AIM["rpm"]]
        good = {scale.rpm(TEAR_A), scale.rpm(TEAR_B)}
        torn = sorted(set(seen) - good)
        self.rig.set(turning=True, **VECTORS[0][1])
        if e["tears"] < 20 or len(seen) < 50:
            return FAIL, "the trial did not run: %d changes made between the two halves, %d readings back" % (e["tears"], len(seen))
        if torn:
            return FAIL, "%d of %d readings were neither value: %s rpm. The ECU only ever held 3000 or 4000." % (
                sum(v not in good for v in seen), len(seen), ", ".join(str(v) for v in torn[:6]))
        if set(seen) != good:
            return FAIL, "only %s rpm ever arrived, though the ECU changed %d times" % (seen[0], e["tears"])
        return PASS, "the speed changed between its two halves %d times; all %d readings were 3000 or 4000 rpm" % (e["tears"], len(seen))

    def drops(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.rig.clear()
        self.rig.fault(drop=2)
        self.wait(8.0)
        e, a = self.rig.ecu(), self.rig.aim()
        self.rig.fault()
        said = "%d of %d requests went unanswered; %d engine speeds reached the logger in 8 s" % (e["dropped"], e["req"], a["rpm"].count)
        if e["dropped"] < 5:
            return FAIL, "the trial did not run: " + said
        # Two misses running on the same request and the box lets go and looks again, which takes it a
        # moment. What matters to a logger is that the readings keep coming.
        if a["rpm"].count < 60:
            return FAIL, "the stream kept stopping. " + said
        return PASS, said + (", the longest wait between two %d ms" % a["rpm"].max_gap if a["rpm"].max_gap > 150 else "")

    def lost(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.wait(1.0)
        self.rig.clear()
        self.wait(0.6)
        if not self.stream_running():
            return SKIP, "no AiM stream to watch stop"
        self.rig.fault(mute=1)
        stopped, took = self.until(self.stream_stopped, 8)
        if not stopped:
            self.rig.fault()
            return FAIL, "the ECU has said nothing for 8 s and the logger is still being sent readings"
        self.rig.fault()
        back, again = self.until(self.stream_running, FIND_SECONDS)
        if not back:
            return FAIL, "the stream stopped %.1f s after the ECU went quiet, but did not come back in %d s once it answered again" % (took - 1.5, FIND_SECONDS)
        return PASS, "stream stopped %.1f s after the ECU went quiet, back %.1f s after it answered again" % (max(0.0, took - 1.5), again)

    def key_cycle(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.rig.clear()
        self.rig.key("off")
        self.wait(3.0)                          # long enough for the box to have given it up
        self.rig.key("on")
        found, took = self.until(self.polling, FIND_SECONDS)
        e = self.rig.ecu()
        if not found:
            return FAIL, "the box did not find the ECU again in %d s after the key came back on (%d handshakes refused)" % (FIND_SECONDS, e["hsbad"])
        if e["hs"] != 1:
            return FAIL, "found again, but with %d handshakes where one was needed" % e["hs"]
        return PASS, "found again %.1f s after key on, by the handshake (gaps %d and %d ms)" % (took, e["g1"], e["g2"])

    def noise(self):
        if not self.rig.ecu()["line"]:
            return SKIP, "the rig is not on the box's K line"
        self.rig.key("off")
        self.until(lambda: self.rig.aim()["age"] > 1500 or self.rig.aim()["packets"] == 0, 6)
        self.rig.clear()
        self.rig.fault(noise=1)
        self.rig.key("on")
        self.wait(14.0)
        e, a = self.rig.ecu(), self.rig.aim()
        self.rig.fault()
        self.rig.key("off")
        self.wait(0.5)
        self.rig.key("on")
        if e["noise"] < 10:
            return FAIL, "the trial did not run: the box sent only %d bytes at a line that answers FFh to everything" % e["noise"]
        if a["packets"]:
            return FAIL, "a line that answers FFh to every byte was taken for an ECU: %d readings were sent to the logger" % a["packets"]
        return PASS, "FFh came back to all %d bytes the box sent in 14 s, and it sent the logger nothing" % e["noise"]

    def lambda_live(self):
        why = self.normal()
        if why:
            return SKIP, why
        seen = []
        for mv in (800, 1600, 2400):
            self.rig.dac(one=self.rig.code_for(mv))
            self.wait(1.0)
            self.rig.clear()
            self.wait(1.2)
            c = self.rig.aim()["lambda"]
            seen.append((mv, c.value if c.count else None))
        self.rig.dac(one=0)
        got = [(mv, v) for mv, v in seen if v is not None]
        if not got:
            return SKIP, ("no lambda in the stream at 0.8, 1.6 or 2.4 V. The box sends it only once wideband 1 has a calibration "
                          "(set in the app) and the voltage is inside it.")
        words = ", ".join("%.1f V: %s" % (mv / 1000, "%.3f" % (v / 1000) if v is not None else "nothing") for mv, v in seen)
        values = [v for _, v in got]
        if len(got) >= 2 and len(set(values)) == 1:
            return FAIL, "lambda does not move with the voltage: " + words
        if len(got) >= 2 and values != sorted(values) and values != sorted(values, reverse=True):
            return FAIL, "lambda goes up and down as the voltage rises: " + words
        return PASS, words

    def wideband_volts(self):
        self.rig.fault()
        self.rig.key("off")                    # the box will not leave an ECU that is answering
        try:
            self.box.bench(True)
        except LinkError as e:
            self.rig.key("on")
            return FAIL, str(e)
        rows = []
        try:
            for code in (20, 70, 120, 170, 220):
                other = 240 - code               # the two go opposite ways, so one leaking into the other shows
                self.rig.dac(one=code, two=other)
                self.wait(0.5)
                found, mv1, mv2 = self.box.adc()
                if not found:
                    return FAIL, "the box's wideband ADC is not answering"
                rows.append((self.rig.millivolts(code), mv1, self.rig.millivolts(other), mv2))
        finally:
            self.rig.dac(one=0, two=0)
            try:
                self.box.bench(False)
            finally:
                self.rig.key("on")
        measured = self.rig.dac_points is not None
        gain_slack, offset_slack = (0.03, 40) if measured else (0.10, 160)
        wrong, said = [], []
        for n, (xs, ys) in enumerate((([r[0] for r in rows], [r[1] for r in rows]), ([r[2] for r in rows], [r[3] for r in rows])), 1):
            slope, offset, worst = fit(xs, ys)
            said.append("input %d reads %.3f x %+.0f mV, straight to %.0f mV" % (n, slope, offset, worst))
            if abs(slope - 1) > gain_slack or abs(offset) > offset_slack:
                wrong.append("input %d: %s where the rig put out %s mV" % (n, ", ".join("%d" % y for y in ys), ", ".join("%.0f" % x for x in xs)))
            elif worst > 30:
                wrong.append("input %d is not a straight line: off by up to %.0f mV" % (n, worst))
        if wrong:
            return FAIL, "; ".join(wrong) + ("" if measured else ". The rig's outputs are only nominal: measure them (Wiring) for a closer test.")
        return PASS, "; ".join(said) + (" (rig outputs as measured)" if measured else " (rig outputs nominal, give or take a tenth)")

    def aim_pattern(self):
        """No ECU and no K wire: the box is told to send a fixed set of readings, and the rig reads them."""
        self.rig.fault()
        self.rig.key("off")
        try:
            self.box.bench(True)
        except LinkError as e:
            return FAIL, str(e)
        try:
            try:
                self.box.aim_pattern(True)
            except LinkError as e:
                if "unknown" in str(e):
                    return SKIP, "this box's firmware has no AiM test pattern. It came in with 0.10: update the box."
                raise
            self.wait(1.0)
            self.rig.clear()
            self.wait(5.0)
            a = self.rig.aim()
            self.box.aim_pattern(False)
        finally:
            try:
                self.box.bench(False)
            except LinkError:
                pass
            self.rig.key("on")
        if a["packets"] == 0:
            pins = self.rig.link.ask("@lines")
            return FAIL, ("nothing arrived from the AiM terminal in 5 s (the rig's pin reads %s, and should rest at 0). Check J4 lower to the 33 k, "
                          "the 47 k and the diode to ground, and that it is IO27." % pins["aim"])
        wrong, rates = self.stream_faults(a, with_lambda=True)
        for channel, want in scale.PATTERN.items():
            if a[channel].count and a[channel].value != want:
                wrong.append("%s reads %s, the pattern says %s" % (channel, scale.aim_words(channel, a[channel].value), scale.aim_words(channel, want)))
        if wrong:
            return FAIL, "; ".join(wrong)
        return PASS, "%d packets in 5 s, every sum good, every value as sent: %s" % (
            a["packets"], ", ".join(scale.aim_words(k, v) if k != "lambda" else "lambda " + scale.aim_words(k, v) for k, v in scale.PATTERN.items()))

    # ---- with somebody there

    def cold_start(self):
        self.rig.fault()
        self.rig.set(turning=True, **VECTORS[0][1])
        self.rig.clear()
        self.rig.key("auto")
        state = {"down": False, "up_at": None}

        def look():
            e = self.rig.ecu()
            if not e["line"]:
                state["down"] = True
                return False, "box off"
            if not state["down"]:
                return False, "waiting for the box to go off"
            if state["up_at"] is None:
                state["up_at"] = time.monotonic()
            if e["hs"] and self.polling():
                return True, "found"
            return False, "box on, %.0f s" % (time.monotonic() - state["up_at"])

        done = self.operator.watch("Box and ECU powered together",
                                   "Switch the box's 12 V off, count to three, and switch it on again.\n\n"
                                   "The rig's ECU comes on with it, as on the bike, and announces itself once.", look)
        e = self.rig.ecu()
        self.rig.key("on" if e["line"] else "off")
        if done is None:
            return SKIP, ""
        took = time.monotonic() - state["up_at"]
        if e["wakes"] != 1:
            return FAIL, "the ECU announced itself %d times, where once was expected" % e["wakes"]
        if took > 6:
            return FAIL, "found, but %.1f s after power came on: the announcement was probably missed" % took
        return PASS, "found %.1f s after power on, on the first handshake (gaps %d and %d ms)" % (took, e["g1"], e["g2"])

    def phone_test(self):
        why = self.normal()
        if why:
            return SKIP, why
        self.rig.set(rpm=0, turning=False)      # the ECU ignores test mode with the engine turning
        self.rig.fault(testpercent=10)
        self.rig.clear()

        def look():
            e = self.rig.ecu()
            if e["tests"]:
                return e["test"] == 0, "test %02Xh %s" % (e["list"][-1], "running" if e["test"] else "done")
            return False, "test mode entered" if e["testmodes"] else "waiting"

        done = self.operator.watch("A test from the phone",
                                   "In the app, connect to the box and run any actuator test: the tachometer one is short.\n\n"
                                   "The rig's ECU will say it passed. Nothing is connected to be driven.", look)
        e = self.rig.ecu()
        self.rig.fault()
        self.rig.set(turning=True, **VECTORS[0][1])
        if done is None:
            return SKIP, ""
        if e["forbidden"]:
            return FAIL, "8Eh or 8Fh reached the line"
        return PASS, "the ECU was asked for test %s and ran it" % ", ".join("%02Xh" % t for t in e["list"])

    # ------------------------------------------------------------ running them

    def run(self, only=None, guided=True, started=lambda title: None, finished=lambda result: None):
        """[only] is a set of keys. Returns the results; [finished] gets each as it is known."""
        results = []

        def step(check):
            started(check.title)
            if check.box and not self.box:
                outcome, detail = SKIP, "needs the box's own serial port (J5) plugged in as well"
            else:
                try:
                    outcome, detail = getattr(self, check.work)()
                except LinkError as e:
                    outcome, detail = FAIL, str(e)
            result = Result(check.title, outcome, detail)
            results.append(result)
            finished(result)

        step(FIRST)
        if not self.info:
            return results
        try:
            for check in CHECKS:
                if check is not FIRST and (only is None or check.key in only) and (guided or not check.person):
                    step(check)
        finally:
            try:                                # leave the rig as a well-behaved ECU with the key on
                self.rig.fault()
                self.rig.feed(False)
                self.rig.dac(one=0, two=0)
            except Exception:
                pass
        return results


def fit(xs, ys):
    """The straight line through the points: (slope, offset, the furthest any point is from it)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    offset = my - slope * mx
    return slope, offset, max(abs(y - (slope * x + offset)) for x, y in zip(xs, ys))
