"""python -m unittest, from this folder. A pretend box answers the commands; no serial port needed."""
import tempfile
import time
import unittest
from unittest import mock

from boxtool import report
from boxtool import checks
from boxtool.checks import SKIP, CHECKS, FAIL, NOT_RUN, PASS, Bench, Operator
from boxtool.cli import chosen
from boxtool.firmware import NotFirmware, version_of
from boxtool.flash import _Ears
from boxtool.journal import Journal
from boxtool.link import Link, LinkError, fields


class Pretend:
    """Stands in for the serial port. [answers] maps a command to the text the box sends back."""
    def __init__(self, answers):
        self.answers, self.out, self.asked = answers, b"", []
    in_waiting = 1

    def write(self, data):
        command = data.decode().strip()
        self.asked.append(command)
        # the box's own log runs through everything, sometimes on the same line
        self.out += b"[   12s] handshake\n[   13s] star" + b"\n" + self.answers.get(command, "@error unknown").encode() + b"\n"

    def read(self, n):
        data, self.out = self.out[:7], self.out[7:]      # cut anywhere
        if not data:
            time.sleep(0.005)
        return data

    def close(self): pass


GOOD = {"@info": "@info version=0.5 slot=app0 trial=0 setup=0 mac=A1B2C3D4E5F6 flash=4194304 rev=301 reset=1 heap=9 state=1 name=My 916",
        "@bench on": "@bench on", "@bench off": "@bench off", "@adc": "@adc found=1 mv1=3300 mv2=-3300",
        "@echo": "@echo done=1 a=12/12/0 b=192/192/0", "@low": "@line hears=0", "@high": "@line hears=1",
        "@radio": "@radio wifi=1 seen=4 best=-50 bluetooth=1 name=My 916"}


REV_D = {**GOOD,
         "@info": "@info version=0.11 slot=app0 trial=0 setup=0 mac=A1B2C3D4E5F6 flash=16777216 rev=301 reset=1 heap=9 state=1 "
                  "board=D flashmb=16 adc2=1 motion=1 gps=1 card=0 can=1 heard=0 ridelog=1 name=My 916",
         "@spare": "@spare found=1 ain1=12 ain2=-3 therm=3298 ohm=0 rail5=5012 supply=13870 button=0 presses=0",
         "@imu": "@imu found=1 ax=12 ay=-40 az=1003 gx=0 gy=1 gz=-2",
         "@gps": "@gps heard=1 good=42 bad=0 fixes=7 valid=0 age=300 lat=0 lon=0 kmh100=0 sats=0 hdop10=0 alt=0 utc=0 hz10=100 asked=1 answer=0",
         "@can": "@can on=1 kbps=500 frames=0 last=0",
         "@log test flash": "@log test=1 where=2 rows=120 back=120",
         "@log test card": "@log test=1 where=0 rows=120 back=-1"}


def link(answers):
    l = Link.__new__(Link)
    l.log, l.cancelled, l.serial, l.partial = (lambda s: None), (lambda: False), Pretend(answers), b""
    return l


def outcomes(answers, **kw):
    return {r.title: r.outcome for r in Bench(link(answers), Operator(), **kw).run(guided=False)}


class Tests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(checks, "ADC_SECONDS", 0.2)
        patch.start()
        self.addCleanup(patch.stop)

    def test_good_board(self):
        self.assertEqual(set(outcomes(GOOD, expected="0.5").values()), {PASS})

    def test_each_fault_is_caught(self):
        for command, answer, title in (
                ("@adc", "@adc found=0 mv1=0 mv2=0", "Wideband ADC"),
                ("@echo", "@echo done=1 a=12/12/0 b=191/192/1", "K driver, echo"),
                ("@echo", "@echo done=1 a=0/0/0 b=0/0/0", "K driver, echo"),
                ("@low", "@line hears=1", "K driver, levels"),
                ("@radio", "@radio wifi=1 seen=0 best=-127 bluetooth=1 name=x", "Wifi and Bluetooth"),
                ("@radio", "@radio wifi=1 seen=3 best=-60 bluetooth=0 name=x", "Wifi and Bluetooth"),
                ("@info", GOOD["@info"].replace("4194304", "2097152"), "Box answers")):
            got = outcomes({**GOOD, command: answer})
            self.assertEqual([t for t, o in got.items() if o == FAIL], [title], answer)

    def test_rev_d(self):
        got = outcomes(REV_D, expected="0.11")
        self.assertEqual({t: o for t, o in got.items() if o != PASS}, {"Rev D: card": SKIP})        # no card in: nothing to test, nothing wrong
        self.assertEqual([t for t in got if t.startswith("Rev D")],
                         ["Rev D: spare inputs and supply", "Rev D: motion chip", "Rev D: GPS receiver", "Rev D: CAN", "Rev D: ride log in flash", "Rev D: card"])
        self.assertEqual(outcomes({**REV_D, "@log test card": "@log test=1 where=1 rows=120 back=120"})["Rev D: card"], PASS)
        with mock.patch.object(checks, "PART_SECONDS", 0.2), mock.patch.object(checks, "GPS_SECONDS", 0.2):
            for command, answer, title in (
                    ("@spare", "@spare found=0 ain1=0 ain2=0 therm=0 ohm=0 rail5=0 supply=13870 button=0 presses=0", "Rev D: spare inputs and supply"),
                    ("@spare", REV_D["@spare"].replace("rail5=5012", "rail5=4300"), "Rev D: spare inputs and supply"),
                    ("@imu", "@imu found=0 ax=0 ay=0 az=0 gx=0 gy=0 gz=0", "Rev D: motion chip"),
                    ("@imu", REV_D["@imu"].replace("az=1003", "az=1900"), "Rev D: motion chip"),
                    ("@gps", REV_D["@gps"].replace("heard=1 good=42", "heard=0 good=0"), "Rev D: GPS receiver"),
                    ("@gps", REV_D["@gps"].replace("bad=0", "bad=30"), "Rev D: GPS receiver"),
                    ("@can", "@can on=0 kbps=500 frames=0 last=0", "Rev D: CAN"),
                    ("@log test flash", "@log test=1 where=2 rows=120 back=119", "Rev D: ride log in flash"),
                    ("@log test flash", "@log test=1 where=0 rows=120 back=-1", "Rev D: ride log in flash"),
                    ("@log test card", "@log test=1 where=1 rows=120 back=64", "Rev D: card"),
                    ("@info", REV_D["@info"].replace("flashmb=16", "flashmb=4"), "Box answers")):
                got = outcomes({**REV_D, command: answer})
                self.assertEqual([t for t, o in got.items() if o == FAIL], [title], answer)
        # on USB alone there is no 5 V rail to judge, and that is said, not failed
        usb = Bench(link({**REV_D, "@spare": REV_D["@spare"].replace("rail5=5012 supply=13870", "rail5=20 supply=0")}), Operator())
        usb.info = {"board": "D"}
        outcome, said = usb.spare()
        self.assertEqual(outcome, PASS)
        self.assertIn("need 12 V", said)

    def test_a_rev_b_is_not_asked_about_what_it_has_not_got(self):
        for info in (GOOD["@info"], GOOD["@info"].replace(" name=", " board=B flashmb=4 adc2=0 motion=0 gps=0 card=0 can=0 heard=0 ridelog=0 name=")):
            l = link({**GOOD, "@info": info})
            results = Bench(l, Operator()).run(guided=False)
            self.assertEqual({r.outcome for r in results}, {PASS})
            self.assertFalse([r.title for r in results if r.title.startswith("Rev D")])
            self.assertFalse([c for c in l.serial.asked if c.startswith(("@spare", "@imu", "@gps", "@can", "@log"))], info)
        said = Bench(link({**GOOD, "@info": GOOD["@info"].replace(" name=", " board=B flashmb=4 name=")}), Operator()).run(only=[])[0].detail
        self.assertIn("a rev B board", said)

    def test_old_firmware(self):
        self.assertEqual(outcomes(GOOD, expected="9.9")["Box answers"], FAIL)

    def test_an_adc_that_comes_and_goes(self):
        class Flaky(Pretend):
            n = 0
            def write(self, data):
                if b"@adc" in data:
                    self.n += 1
                    self.answers = {**self.answers, "@adc": self.say(self.n)}
                super().write(data)
        def result(say):
            l = link(GOOD)
            l.serial = Flaky(GOOD)
            l.serial.say = say
            return Bench(l, Operator()).adc()[0]
        line = "@adc found=%d mv1=0 mv2=0 good=%d retried=%d lost=%d"
        self.assertEqual(result(lambda n: line % (1, n * 20, 0, 0)), PASS)
        self.assertEqual(result(lambda n: line % (1, n * 20, n // 3, 0)), PASS)      # retries that worked
        self.assertEqual(result(lambda n: line % (1, n * 20, n * 5, 0)), FAIL)       # too many of them
        self.assertEqual(result(lambda n: line % (1, n * 20, 5, n // 3)), FAIL)      # readings lost
        self.assertEqual(result(lambda n: "@adc found=%d mv1=0 mv2=0" % (n != 3)), FAIL)     # 0.5, one gap

    def test_chosen_checks(self):
        l = link(GOOD)
        results = Bench(l, Operator()).run({"echo", "radio"})
        self.assertEqual([r.title for r in results], ["Box answers", "K driver, echo", "Wifi and Bluetooth"])
        self.assertNotIn("@adc", l.serial.asked)
        self.assertEqual(chosen("wb1, LED"), {"wb1", "led"})
        self.assertEqual(len(chosen("wb")), 4)
        self.assertRaises(LinkError, chosen, "nonsense")
        self.assertEqual(sum(r.outcome == NOT_RUN for r in report.complete(results)), len([c for c in CHECKS if not c.rev_d]) - 3)
        self.assertIn("nothing failed, 13 not done", report.text(results, {}, "1.1"))
        for c in CHECKS:
            self.assertTrue(callable(getattr(Bench, c.work)), c.key)

    def test_a_slow_person_does_not_end_bench_mode(self):
        class Slow(Operator):
            def watch(self, title, text, look, yes_no=False, every=0.3):
                for _ in range(5):
                    look(); time.sleep(0.02)
                return True
        l = link({**GOOD, "@button": "@button down=0 presses=0"})
        with mock.patch.object(checks, "KEEP_ALIVE", 0.03):
            self.assertEqual(Bench(l, Slow()).run({"supplies"})[-1].outcome, PASS)
        self.assertIn("@button", l.serial.asked)

    def test_bench_mode_that_ended_is_turned_on_again(self):
        class Lapsed(Pretend):
            ons = 0
            def write(self, data):
                self.ons += b"@bench on" in data
                self.answers = {**GOOD, "@echo": "@error bench is off" if self.ons < 2 else GOOD["@echo"]}
                super().write(data)
        l = link(GOOD)
        l.serial = Lapsed(GOOD)
        self.assertEqual(Bench(l, Operator()).run({"echo"})[-1].outcome, PASS)

    def test_stops_with_an_ecu_there(self):
        l = link({**GOOD, "@bench on": "@bench refused an ECU is answering"})
        results = Bench(l, Operator()).run()
        self.assertEqual(results[-1].outcome, FAIL)
        self.assertIn("ECU", results[-1].detail)
        self.assertNotIn("@low", l.serial.asked)

    def test_lines_are_let_go_and_bench_mode_left(self):
        l = link(GOOD)
        Bench(l, Operator()).run(guided=False)
        self.assertGreater(l.serial.asked.index("@high"), l.serial.asked.index("@low"))
        self.assertEqual(l.serial.asked[-1], "@bench off")

    def test_what_the_chip_says_as_it_starts(self):
        def hear(text):
            class Line:
                data, in_waiting = text, 9
                def read(self, n):
                    out, self.data = self.data[:n], self.data[n:]
                    return out
            ears = _Ears(Line(), said.append)
            ears.listen(0.05)
            return ears
        said = []
        self.assertTrue(hear(b"rst:0x1 (POWERON_RESET),boot:0x3 (DOWNLOAD_BOOT(UART0/UART1/SDIO_REI_REO_V2))\r\nwaiting for download\r\n").download)
        self.assertTrue(hear(b"rst:0x1 (POWERON_RESET),boot:0xf (UART_BOOT(UART0))\r\n").download)
        self.assertTrue(hear(b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n").normal)
        # a blank chip restarts for ever by itself: not a button pressed wrongly
        said.clear()
        blank = hear(b"rst:0x10 (RTCWDT_RTC_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n" + b"invalid header: 0xffffffff\r\n" * 9)
        blank.flush()
        self.assertFalse(blank.normal or blank.download)
        self.assertTrue(blank.blank)
        self.assertEqual(len(said), 3, said)

    def test_the_log_keeps_everything_and_shows_less(self):
        with tempfile.TemporaryDirectory() as d:
            shown = []
            log = Journal(shown.append, d)
            for i in range(20):
                log("> @adc")
                log("< @adc found=1 mv1=%d mv2=-3" % i)
            log("< [  12s] handshake")
            log("< [  13s] handshake")
            log.close()
            self.assertEqual(len(log.path.read_text().splitlines()), 43)
            self.assertEqual(len(shown), 5, shown)

    def test_words(self):
        self.assertEqual(fields("wifi=1 name=My 916")["name"], "My 916")
        self.assertEqual(version_of(b"\xE9" + b"16M-BOX-FIRMWARE:\0" + b"x" * 9 + b"16M-BOX-FIRMWARE:0.5;"), "0.5")
        for bad in (b"\xE9 no marker", b"<html>16M-BOX-FIRMWARE:0.5;"):
            self.assertRaises(NotFirmware, version_of, bad)
        with self.assertRaises(LinkError):
            link({}).ask("@adc")
        bench = Bench(link(GOOD), Operator())
        self.assertIn("nothing failed, 11 not done", report.text(bench.run(guided=False), bench.info, "1.0"))


if __name__ == "__main__":
    unittest.main()
