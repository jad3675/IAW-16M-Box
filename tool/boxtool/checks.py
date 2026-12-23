"""The bench test, step by step. What a step needs a person for goes through an Operator, which the
window and the command line each provide."""
import time
from dataclasses import dataclass, field
from datetime import datetime

from .link import LinkError

PASS, FAIL, SKIP, NOT_RUN = "pass", "FAIL", "skipped", "not run"
ADC_SECONDS = 5
KEEP_ALIVE = 20      # seconds; the box leaves bench mode after two minutes without a command


@dataclass
class Result:
    title: str
    outcome: str
    detail: str = ""
    at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))


@dataclass(frozen=True)
class Check:
    key: str                # for the command line
    title: str
    work: str               # a method of Bench
    args: tuple = ()
    person: bool = True     # needs somebody at the bench


FIRST = Check("box", "Box answers", "alive", person=False)       # always run: the rest are pointless without it
CHECKS = [
    FIRST,
    Check("adc", "Wideband ADC", "adc", person=False),
    Check("echo", "K driver, echo", "echo", person=False),
    Check("levels", "K driver, levels", "follows", person=False),
    Check("radio", "Wifi and Bluetooth", "radio", person=False),
    Check("supplies", "Supplies", "supplies"),
    Check("high", "K and L resting high", "lines_high"),
    Check("low", "K and L pulled low", "lines_low"),
    Check("led", "LED", "led"),
    Check("button", "BOOT button", "button"),
    Check("wb1", "Wideband 1 signal", "wideband", (1, "WB1", 1)),
    Check("wb1-", "Wideband 1 return", "wideband", (1, "WB1-", -1)),
    Check("wb2", "Wideband 2 signal", "wideband", (2, "WB2", 1)),
    Check("wb2-", "Wideband 2 return", "wideband", (2, "WB2-", -1)),
    Check("aim", "AiM output", "aim"),
    Check("phone", "Wifi seen by a phone", "radio_seen"),
]


class Operator:
    """What a step may ask of whoever is at the bench."""

    def watch(self, title, text, look, yes_no=False, every=0.3):
        """Shows [text] and keeps calling look(), which returns (done, words to show), until it is done
        or the person answers. True, or with [yes_no] their yes or no. None if skipped."""
        raise NotImplementedError


class Bench:
    def __init__(self, link, operator, expected=None):
        self.link, self.operator, self.expected, self.info = link, operator, expected, {}

    # ---- by itself

    def alive(self):
        i = self.info = self.link.ask("@info", tries=4)
        said = "version %s, MAC %s, %d MB flash" % (i["version"], i["mac"], int(i["flash"]) // 1048576)
        if int(i["flash"]) != 4194304:
            return FAIL, said + " (should be 4)"
        if self.expected and i["version"] != self.expected:
            return FAIL, said + ", but this program carries %s. Flash it first." % self.expected
        return PASS, said

    def adc(self):
        """Many looks, not one: a chip that drops out now and then is as much a fault as one that is not there."""
        looks, missing, first, last = 0, 0, None, None
        end = time.monotonic() + ADC_SECONDS
        while time.monotonic() < end or looks < 5:
            last = self.link.ask("@adc")
            first = first or last
            looks += 1
            missing += last["found"] != "1"
            time.sleep(0.05)
        if missing == looks:
            return FAIL, "no answer: U3, R15, R16"
        if "good" not in last:                      # firmware before 0.6 does not count
            return (FAIL if missing else PASS), "there on %d looks of %d" % (looks - missing, looks)
        good, retried, lost = (int(last[k]) - int(first[k]) for k in ("good", "retried", "lost"))
        said = "%d readings, %d retried, %d lost; since it started %s, %s, %s" % (
            good, retried, lost, last["good"], last["retried"], last["lost"])
        # Dropping out is a failure. A retry that worked is not, unless there are a lot of them.
        return (FAIL if missing or lost or good < 20 or retried > good // 20 else PASS), said

    def echo(self):
        e = self.link.ask("@echo", seconds=9, tries=1)
        if e["done"] != "1":
            return FAIL, "the box did not finish"
        words, good = [], True
        for key, speed in (("a", 1200), ("b", 7812)):
            back, sent, wrong = map(int, e[key].split("/"))
            good = good and sent > 0 and back == sent and wrong == 0
            words.append("%d of %d back at %d baud" % (back, sent, speed) + (", %d wrong" % wrong if wrong else ""))
        return (PASS if good else FAIL), ", ".join(words) + ("" if good else ": U1, R1, C3, C4")

    def follows(self):
        try:
            low = self.link.ask("@low")["hears"]
            high = self.link.ask("@high")["hears"]
        finally:
            self.link.ask("@high")
        return (PASS, "low and high both heard") if (low, high) == ("0", "1") else (FAIL, "sent low, heard %s; sent high, heard %s" % (low, high))

    def radio(self):
        r = self.link.ask("@radio", seconds=12, tries=1)
        if r["wifi"] != "1":
            return FAIL, "the box's wifi is off. A short press of BOOT turns it on."
        seen = int(r["seen"])
        said = "network \"%s\" up, " % r["name"] + ("%d others heard, best %s dBm" % (seen, r["best"]) if seen > 0 else "no other network heard")
        if r["bluetooth"] != "1":
            return FAIL, said + "; Bluetooth is not advertising"
        # Hearing nobody may only mean there is nobody: it is for the person to judge.
        return (PASS if seen > 0 else FAIL), said + ", Bluetooth advertising"

    # ---- with a person

    def _yes(self, title, text, bad):
        # Not just asked: the box has to be spoken to meanwhile, or it leaves bench mode while the meter is being found.
        due = [time.monotonic() + KEEP_ALIVE]

        def nudge():
            if time.monotonic() >= due[0]:
                self.link.ask("@button")
                due[0] = time.monotonic() + KEEP_ALIVE
            return False, ""
        answer = self.operator.watch(title, text, nudge, yes_no=True)
        return (SKIP, "") if answer is None else (PASS, "") if answer else (FAIL, bad)

    def supplies(self):
        return self._yes("Supplies", "Meter on DC volts, black on TP7 (ground).\n\n"
                         "TP5 should read 3.2 to 3.4 V.\nTP6 should read a few tenths less than your supply.\n\nBoth right?",
                         "supply wrong: U2, D1, D2")

    def lines_high(self):
        self.link.ask("@high")
        return self._yes("K and L, resting", "Nothing on the K and L terminals. Black on TP7.\n\n"
                         "TP1 (K) and TP2 (L) should both read close to TP6, about 12 V.\n\nBoth right?",
                         "a line is not pulled up: R1 and JP3 for K, R3 and JP4 for L")

    def lines_low(self):
        def hold():
            self.link.ask("@low")
            return False, "holding K and L low"
        # Asked again every couple of seconds, because the box lets go by itself after twenty.
        answer = self.operator.watch("K and L, pulled down", "The box is holding both lines low now. Black on TP7.\n\n"
                                     "TP1 (K) and TP2 (L) should both read under 1.5 V.\n\n"
                                     "This is the only check of the L driver, U5: the box cannot hear L.", hold, yes_no=True)
        self.link.ask("@high")
        return (SKIP, "") if answer is None else (PASS, "") if answer else (FAIL, "a driver is not pulling down: U1 for K (TP1), U5 for L (TP2)")

    def led(self):
        def blink():
            self.link.ask("@led " + ("on" if int(time.monotonic() * 2) % 2 else "off"))
            return False, "blinking"
        answer = self.operator.watch("LED", "Is the LED D3 (bottom left corner) blinking, about once a second?", blink, yes_no=True, every=0.1)
        return (SKIP, "") if answer is None else (PASS, "") if answer else (FAIL, "D3 or R2")

    def button(self):
        start = int(self.link.ask("@button")["presses"])

        def look():
            b = self.link.ask("@button")
            return int(b["presses"]) != start, "down" if b["down"] == "1" else "up"
        answer = self.operator.watch("BOOT button", "Press BOOT (SW2, by the 6-pin header) once.", look)
        return (SKIP, "") if answer is None else (PASS, "press seen")

    def wideband(self, channel, terminal, sign):
        want = 3300 * sign

        def look():
            mv = int(self.link.ask("@adc")["mv%d" % channel])
            seen.append(mv)
            return abs(mv - want) < 200, "reads %.2f V" % (mv / 1000)
        seen = []
        answer = self.operator.watch("Wideband %d, %s" % (channel, terminal),
                                     "Jumper from J5 pin 6 (3.3 V, the end furthest from the module's antenna) to the %s terminal, and nothing else "
                                     "on the wideband terminals.\n\nWaiting for about %+.1f V. The step finishes by itself." % (terminal, want / 1000), look)
        return (SKIP, "last read %.2f V" % (seen[-1] / 1000) if seen else "") if answer is None else (PASS, "read %.2f V" % (seen[-1] / 1000))

    def aim(self):
        return self._yes("AiM output", "Take the jumper off first.\n\nBlack on TP7. Red on AiM: J4, the lower of its two terminals. "
                         "J4 is the block next to the 12 V one, so check it is not that.\n\n"
                         "It should rest at a negative voltage, about -5 to -6 V.\n\nRight?", "no RS-232 level: U4 and C14 to C18")

    def radio_seen(self):
        return self._yes("Seen by a phone", "Look at the wifi list on your phone, standing a few feet away.\n\n"
                         "Is \"%s\" there?" % self.info.get("name", "16M Box"), "not seen by the phone")

    def _bench_on(self):
        """None, or why not."""
        try:
            mode = self.link.ask("@bench on", seconds=11, tries=1)[""]
        except LinkError as e:
            mode = str(e)
        if mode == "on":
            return None
        return "an ECU is answering. Take the bike off the K and L terminals." if "ECU" in mode else mode

    def run(self, only=None, guided=True, started=lambda title: None, finished=lambda result: None):
        """The checks whose keys are in [only], or all of them, in order. A failure does not stop the
        rest, unless the box is not answering at all."""
        results = []

        def done(result):
            results.append(result)
            self.link.log("%s: %s %s" % (result.title, result.outcome, result.detail))
            finished(result)

        def step(check):
            started(check.title)
            self.link.log("Check: " + check.title)
            work = getattr(self, check.work)
            try:
                try:
                    outcome, detail = work(*check.args)
                except LinkError as e:
                    # it has left bench mode, or restarted: once more
                    if "bench is off" not in str(e) or self._bench_on() is not None:
                        raise
                    self.link.log("Bench mode had ended. On again, and the check again.")
                    outcome, detail = work(*check.args)
            except LinkError as e:
                outcome, detail = FAIL, str(e)
            done(Result(check.title, outcome, detail))

        step(FIRST)
        chosen = [c for c in CHECKS if c is not FIRST and (only is None or c.key in only) and (guided or not c.person)]
        if not self.info or not chosen:
            return results
        why = self._bench_on()
        if why:
            done(Result("Bench mode", FAIL, why))
            return results
        try:
            for check in chosen:
                step(check)
        finally:
            try:
                self.link.ask("@bench off", seconds=8)
            except Exception:
                pass            # it ends by itself in two minutes
        return results


def wait_for_start(link, seconds=60):
    """After flashing: waits for the tap on RESET, seen as the box's first words."""
    for line in link.lines(seconds):
        if line and "16M daughter box, firmware" in line:
            end = time.monotonic() + 2.5          # let it bring the radios up
            for _ in link.lines(2.5):
                if time.monotonic() > end:
                    break
            return True
    return False
