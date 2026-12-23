"""python -m unittest, from this folder. A pretend box answers the commands; no serial port needed."""
import tempfile
import time
import unittest
from unittest import mock

from boxtool import report
from boxtool import checks
from boxtool.checks import CHECKS, FAIL, NOT_RUN, PASS, Bench, Operator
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
        self.assertEqual(sum(r.outcome == NOT_RUN for r in report.complete(results)), len(CHECKS) - 3)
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
