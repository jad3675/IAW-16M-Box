"""python -m unittest, from this folder.

The scaling and the small parts need nothing. The rest runs the real checks against rig-desk: the
rig's own code and the box's own protocol engine on a pretend wire (firmware/host/rig_desk.cpp).
run_tests.py builds that and says where it is in RIG_DESK; without it those tests are skipped.
RIG_FULL=1 runs every check and the three ways of leaving a wire off, which takes about four minutes.
"""
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from rigtool import aim, report, scale
from rigtool.box import Box
from rigtool.checks import CHECKS, FAIL, NOT_RUN, PASS, SKIP, Bench, Operator, Result, fit
from rigtool.cli import chosen
from rigtool.link import LinkError, fields
from rigtool.rig import Rig
from rigtool.session import find

HERE = Path(__file__).resolve().parent
DESK = os.environ.get("RIG_DESK")
ENGINE = os.environ.get("M16BOX_HOST")
FULL = os.environ.get("RIG_FULL") == "1"


class Small(unittest.TestCase):
    @unittest.skipUnless(ENGINE, "needs the box's engine built for a desk (M16BOX_HOST)")
    def test_scaling_is_the_boxs(self):
        """Every byte and a spread of words, against what the box's own code makes of them."""
        lines = subprocess.run([ENGINE, "--scale"], capture_output=True, text=True, check=True).stdout.split("\n")
        seen = 0
        for line in lines:
            f = line.split()
            if not f:
                continue
            if f[0] == "B":
                raw, words, tenths, temp, mv = (int(x) for x in f[1:6])
                self.assertEqual((scale.throttle_words(raw), scale.throttle_tenths(raw), scale.temp_c(raw), scale.battery_mv(raw)),
                                 (words, tenths, temp, mv), "byte %d" % raw)
            elif f[0] == "W":
                self.assertEqual(scale.rpm(int(f[1])), int(f[2]), "word " + f[1])
            seen += 1
        self.assertGreater(seen, 900)

    def test_there_and_back(self):
        for rpm in (0, 900, 1100, 3000, 6000, 11000):
            self.assertLessEqual(abs(scale.rpm(scale.rev_word(rpm)) - rpm), rpm // 400 + 1, rpm)
        for degrees in (0, 5, 20, 35, 60, 85):
            self.assertLessEqual(abs(scale.throttle_tenths(scale.tps_raw(degrees)) - degrees * 10), 4, degrees)
        self.assertEqual(scale.temp_c(scale.temp_raw(-10)), -10)
        self.assertEqual(scale.battery_mv(scale.battery_raw(13.9)), 13875)
        self.assertEqual(scale.aim_expected({"rev": 5000, "tps": 8, "water": 135, "air": 78, "battery": 222}),
                         {"rpm": 3000, "throttle": 0, "battery": 1387, "water": 1800, "air": 1230})
        self.assertEqual([scale.aim_words(*x) for x in (("rpm", 3000), ("water", 1800), ("battery", 1387), ("lambda", 1005), ("throttle", 349))],
                         ["3000 rpm", "80 C", "13.87 V", "1.005", "34.9 deg"])

    def test_small_parts(self):
        self.assertEqual(fields("a=1 b=2 name=My 916")["name"], "My 916")
        slope, offset, worst = fit([0, 1000, 2000], [8, 1018, 2028])
        self.assertAlmostEqual(slope, 1.01)
        self.assertAlmostEqual(offset, 8)
        self.assertLess(worst, 1e-6)
        self.assertEqual(chosen("find, val"), {"find", "values"})
        self.assertEqual(chosen("aim"), {"aim"})
        self.assertEqual(chosen("l"), {"l"})                      # a whole key wins over the start of others
        with self.assertRaises(LinkError):
            chosen("nope")
        done = report.complete([Result("Rig answers", PASS, "fine"), Result("Box finds the ECU", FAIL, "nothing")])
        self.assertEqual(len(done), len(CHECKS))
        self.assertEqual(report.verdict(done), "1 failed, %d not done" % (len(CHECKS) - 2))
        text = report.text(done, {"rig": "1.0", "mac": "AA"}, {}, "1.0")
        self.assertIn("its own port was not connected", text)
        self.assertIn(NOT_RUN, text)

    def test_aim_reader(self):
        """Packets are found whatever lies between them, and what lies between is kept, not lost."""
        reader = aim.Reader()
        stream = b"\x00\xA3" + aim.packet(1, 3000) + aim.packet(45, 169)[:4] + b"\x00" + aim.packet(17, 1800)
        found = []
        for i in range(0, len(stream), 3):                  # in pieces, as a serial port hands them over
            found += reader.feed(stream[i:i + 3])
        packets = [some for kind, some in found if kind == "packet"]
        junk = b"".join(some for kind, some in found if kind == "junk")
        self.assertEqual(packets, [aim.packet(1, 3000), aim.packet(17, 1800)])
        self.assertEqual(junk, b"\x00\xA3" + aim.packet(45, 169)[:4] + b"\x00")       # the one with the bad sum, whole
        self.assertEqual(aim.packet(1, 3000), bytes([0x01, 0xA3, 0x0B, 0xB8, 0x67]))
        self.assertEqual(aim.explain(aim.packet(17, 1800)), "11 A3 07 08 C3   Engine coolant temperature: 80.0 C")
        self.assertIn("not in AiM's table", aim.explain(aim.packet(200, 7)))

    def test_aim_against_the_table(self):
        """The box's own pattern, as its schedule sends it, is all as AiM's table has it; a wrong rate and a made-up channel are not."""
        self.assertEqual({ch: aim.CHANNELS[ch].hz for ch in scale.AIM.values()}, {1: 10, 17: 2, 33: 5, 45: 10, 97: 2, 105: 10})
        monitor = aim.Monitor()
        for tick in range(500):                              # five seconds of 10 ms ticks, the box's schedule
            ms, slot = tick * 10, tick % 10
            for channel, name, when in ((1, "rpm", slot == 0), (45, "throttle", slot == 1), (105, "lambda", slot == 2),
                                        (33, "battery", tick % 20 == 3), (17, "water", tick % 50 == 4), (97, "air", tick % 50 == 5)):
                if when:
                    monitor.feed(aim.packet(channel, scale.PATTERN[name]), ms)
        rows = {r[0]: r for r in monitor.rows()}
        self.assertEqual(len(rows), len(aim.CHANNELS))
        self.assertTrue(all(rows[ch][6] for ch in scale.AIM.values()))
        self.assertEqual(rows[17][2:6], ("11 A3 07 08 C3", "80.0 C", "2.0 Hz", "2 Hz"))
        self.assertEqual(rows[105][3], "1.000 lambda")
        self.assertIsNone(rows[5][6])                        # wheel speed: in AiM's table, not sent by the box
        self.assertIn("All of it as AiM's table has it", monitor.summary())

        wrong = aim.Monitor()
        for ms in range(0, 3000, 500):
            wrong.feed(aim.packet(1, 3000) + aim.packet(77, 1), ms)       # rpm twice a second, and a channel AiM has no such
        rows = {r[0]: r for r in wrong.rows()}
        self.assertFalse(rows[1][6])
        self.assertIn("AiM's table says 10", rows[1][7])
        self.assertFalse(rows[77][6])
        self.assertIn("Channels not as AiM's table: 1, 77", wrong.summary())

    def test_dac_by_the_meter(self):
        rig = Rig.__new__(Rig)
        rig.dac_points = None
        self.assertEqual(rig.code_for(1650), 128)
        rig.dac_points = ((30, 450.0), (220, 2800.0))
        self.assertAlmostEqual(rig.millivolts(125), 1625.0)
        self.assertEqual(rig.code_for(1625), 125)


def free_ports():
    out = []
    for _ in range(2):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        out.append(s)
    ports = [s.getsockname()[1] for s in out]
    for s in out:
        s.close()
    return ports


@unittest.skipUnless(DESK, "needs rig-desk built (RIG_DESK)")
class OnTheDesk(unittest.TestCase):
    def bench(self, *flags, box=True):
        a, b = free_ports()
        desk = subprocess.Popen([DESK, str(a), str(b), *flags], stdout=subprocess.DEVNULL)
        self.addCleanup(desk.wait)
        self.addCleanup(desk.terminate)
        time.sleep(0.5)
        log = []
        rig = Rig("socket://127.0.0.1:%d" % a, log.append)
        self.addCleanup(rig.close)
        the_box = None
        if box:
            the_box = Box("socket://127.0.0.1:%d" % b, log.append)
            self.addCleanup(the_box.close)
        self.ports = ("socket://127.0.0.1:%d" % a, "socket://127.0.0.1:%d" % b)
        return Bench(rig, Operator(), the_box, expected="1.1"), log

    def run_checks(self, bench, only):
        return {r.title: r for r in bench.run(only, guided=False)}

    def titled(self, *keys):
        return [c.title for c in CHECKS if c.key in keys]

    def test_a_good_box(self):
        bench, log = self.bench()
        only = None if FULL else {"box", "line", "find", "l", "talk", "aim", "values", "lambda", "volts", "aimout"}
        results = self.run_checks(bench, only)
        for c in CHECKS:
            if c.person or (only and c.key not in only and c.key != "rig"):
                self.assertNotIn(c.title, results)
            else:
                self.assertEqual(results[c.title].outcome, PASS, "%s: %s" % (c.title, results[c.title].detail))
        self.assertIn("108 and 108 ms", results["Box finds the ECU"].detail)
        self.assertIn("each exactly as the ECU gave it", results["ECU values reach the logger"].detail)
        # the desk's first wideband input is made to read 1% high and 8 mV up
        self.assertIn("input 1 reads 1.010 x", results["Wideband inputs read true"].detail)
        self.assertTrue(any("@key on" in line for line in log))
        # it is left as a well-behaved ECU with the box reading it
        self.assertTrue(bench.until(bench.polling, 16)[0], "the box is not reading the ECU after the run")
        e = bench.rig.ecu()
        self.assertTrue(e["key"] and e["diag"] and not e["forbidden"])

    def test_the_wrong_rig_firmware(self):
        bench, _ = self.bench(box=False)
        bench.expected = "9.9"
        results = self.run_checks(bench, {"line"})
        self.assertEqual(results["Rig answers"].outcome, FAIL)
        self.assertIn("flash the rig first", results["Rig answers"].detail)

    def test_ports_are_found(self):
        bench, _ = self.bench(box=False)
        bench.rig.close()                       # a port serves one program at a time, the desk's as a real one does
        old = os.environ.get("RIGTOOL_PORTS")
        os.environ["RIGTOOL_PORTS"] = "%s,%s" % (self.ports[1], self.ports[0])
        try:
            self.assertEqual(find(), self.ports)
        finally:
            os.environ.pop("RIGTOOL_PORTS") if old is None else os.environ.__setitem__("RIGTOOL_PORTS", old)

    @unittest.skipUnless(FULL, "RIG_FULL=1")
    def test_no_l_wire(self):
        bench, _ = self.bench("--no-l", box=False)
        results = self.run_checks(bench, {"find", "l", "aim"})
        self.assertEqual([results[t].outcome for t in self.titled("find", "l", "aim")], [PASS, FAIL, PASS])
        self.assertIn("nothing on L", results["L wire carries the handshake"].detail)

    @unittest.skipUnless(FULL, "RIG_FULL=1")
    def test_no_aim_wire(self):
        bench, _ = self.bench("--no-aim", box=False)
        results = self.run_checks(bench, {"find", "aim", "values", "lost", "volts"})
        self.assertEqual([results[t].outcome for t in self.titled("find", "aim", "values", "lost", "volts")], [PASS, FAIL, SKIP, SKIP, SKIP])
        self.assertIn("needs the box's own serial port", results["Wideband inputs read true"].detail)

    @unittest.skipUnless(FULL, "RIG_FULL=1")
    def test_no_k_wire(self):
        bench, _ = self.bench("--deaf", box=False)
        results = self.run_checks(bench, {"find", "talk", "tear"})
        self.assertEqual([results[t].outcome for t in self.titled("find", "talk", "tear")], [FAIL, SKIP, SKIP])
        self.assertIn("nothing the ECU understands came from the box", results["Box finds the ECU"].detail)

    def test_wideband_and_aim_with_no_ecu(self):
        """What the window's short test runs. The K wire is off, so nothing here can lean on the pretend ECU."""
        bench, _ = self.bench("--deaf")
        results = self.run_checks(bench, {"box", "volts", "aimout", "find", "noise"})
        self.assertEqual([results[t].outcome for t in self.titled("box", "volts", "aimout")], [PASS, PASS, PASS])
        self.assertIn("3000 rpm, 16.9 deg, 13.87 V, 80 C, 23 C, lambda 1.000", results["AiM output, test pattern"].detail)
        # with no K line the two that need one say so, where "--deaf" leaves the line up and they fail
        self.assertEqual(results["Box finds the ECU"].outcome, FAIL)

    def test_aim_pattern_faults(self):
        bench, _ = self.bench("--no-aim")
        results = self.run_checks(bench, {"aimout"})
        self.assertEqual(results["AiM output, test pattern"].outcome, FAIL)
        self.assertIn("nothing arrived from the AiM terminal", results["AiM output, test pattern"].detail)
        bench, _ = self.bench("--old-box")
        results = self.run_checks(bench, {"aimout"})
        self.assertEqual(results["AiM output, test pattern"].outcome, SKIP)
        self.assertIn("update the box", results["AiM output, test pattern"].detail)

    def test_raw_bytes_from_the_aim_terminal(self):
        """The rig passes on every byte, and they read back as the box's pattern, all as AiM's table has it."""
        bench, _ = self.bench("--deaf")
        bench.rig.id()
        bench.box.bench(True)
        bench.box.aim_pattern(True)
        bench.rig.raw_feed(True)
        bench.rig.link.listen(4.0)
        bench.rig.raw_feed(False)
        monitor = aim.Monitor()
        for ms, data in bench.rig.take_raw():
            monitor.feed(data, ms)
        self.assertGreater(monitor.packets, 120)
        self.assertEqual(monitor.junk, 0)
        self.assertEqual({ch: c.value for ch, c in monitor.seen.items()}, {scale.AIM[k]: v for k, v in scale.PATTERN.items()})
        self.assertTrue(all(monitor.verdict(ch)[0] for ch in monitor.seen), monitor.rows())
        self.assertIn("All of it as AiM's table has it", monitor.summary())

    def test_a_report(self):
        bench, _ = self.bench()
        results = bench.run({"box", "find"}, guided=False)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / report.file_name(bench.box_info_)
            path.write_text(report.text(results, bench.info, bench.box_info_, "1.0"), encoding="utf-8")
            text = path.read_text(encoding="utf-8")
        self.assertIn("16m_rig_DE5C00000002_", path.name)
        self.assertIn("Box: firmware 0.10, MAC DE5C00000002", text)
        self.assertRegex(text, r"Box finds the ECU +pass")
        self.assertIn("Result: nothing failed", text)


if __name__ == "__main__":
    unittest.main()
