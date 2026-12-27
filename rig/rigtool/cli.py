"""The command line. With no arguments, the window."""
import argparse
import sys
import time
from pathlib import Path

from . import __version__, report, scale, settings
from .checks import CHECKS, FAIL, Bench, Operator
from .firmware import Firmware, NotFirmware
from .journal import Journal
from .link import Cancelled, LinkError, ports
from .session import Session


class Terminal(Operator):
    def watch(self, title, text, look, every=0.3):
        print("\n" + text + "\n  (Ctrl-C to skip)")
        try:
            while True:
                done, words = look()
                print("\r  %-40s" % words, end="", flush=True)
                if done:
                    print()
                    return True
                time.sleep(every)
        except KeyboardInterrupt:
            print()
            return None


def chosen(text):
    """ "aim,values" as keys: a whole key, or the start of several."""
    keys = set()
    for word in text.lower().replace(" ", "").split(","):
        hits = {c.key for c in CHECKS if c.key == word} or {c.key for c in CHECKS if word and c.key.startswith(word)}
        if not hits:
            raise LinkError("No check called \"%s\". There are: %s." % (word, ", ".join(c.key for c in CHECKS)))
        keys |= hits
    return keys


def do_ports(args):
    for device, what in ports():
        print(device, what)
    return 0


def do_flash(args):
    from .flash import flash
    firmware = Firmware()
    if not args.rig:
        raise LinkError("Say which port the dev board is on: --rig COM5, for instance. \"ports\" lists them.")
    last = [-1]

    def progress(f):
        if int(f * 100) != last[0]:
            last[0] = int(f * 100)
            print("\r  %3d%%" % last[0], end="" if f < 1 else "\n", flush=True)
    found = flash(args.rig, firmware, log=args.log, progress=progress)
    print("Rig firmware %s is on the board (%s)." % (firmware.version, found["mac"]))
    return 0


def do_test(args):
    if args.list:
        for c in CHECKS:
            print("%-8s %-42s %s" % (c.key, c.title, "needs you" if c.person else "needs the box's own port" if c.box else ""))
        return 0
    only = chosen(args.only) if args.only else None
    expected = None
    try:
        expected = Firmware().version
    except NotFirmware:
        pass
    with Session(args.rig, args.box, args.log) as (rig, box):
        bench = Bench(rig, Terminal(), box, expected)
        results = bench.run(only, guided=not args.auto, started=lambda title: sys.stdout.isatty() and print("%-42s ..." % title, end="\r", flush=True),
                            finished=lambda r: print("%-42s %-8s %s" % (r.title, r.outcome, r.detail)))
    print("\nResult: " + report.verdict(results if only else report.complete(results)))
    if args.report:
        path = Path(args.report)
        path = path / report.file_name(bench.box_info_) if path.is_dir() else path
        path.write_text(report.text(results, bench.info, bench.box_info_, __version__), encoding="utf-8")
        print("Saved " + str(path))
    return 1 if any(r.outcome == FAIL for r in results) else 0


def do_set(args):
    """The rig as an ECU with these readings, left that way."""
    with Session(args.rig, "none", args.log) as (rig, _):
        rig.dac_points = settings.dac_points(settings.load(), rig.id()["mac"])
        rig.fault(**{k: 1 for k in ("mute", "noise") if getattr(args, k)}, **({"drop": args.drop} if args.drop else {}))
        want = {k: getattr(args, k) for k in ("rpm", "throttle", "water", "air", "battery") if getattr(args, k) is not None}
        expected = rig.set(turning=(args.rpm or 1) > 0, **want)
        if args.wb1 is not None or args.wb2 is not None:
            rig.dac(*(None if v is None else rig.code_for(v * 1000) for v in (args.wb1, args.wb2)))
        rig.key("off" if args.key_off else "on")
        print("The ECU now says: " + ", ".join("%s %s" % (k, scale.aim_words(k, v)) for k, v in expected.items()))
    return 0


def do_watch(args):
    """What the logger end is reading and what the ECU end is being asked, once a second."""
    with Session(args.rig, "none", args.log) as (rig, _):
        last = rig.ecu()["req"]
        try:
            while True:
                rig.link.listen(1.0)
                e, a = rig.ecu(), rig.aim()
                reads = " ".join("%s %s" % (k, scale.aim_words(k, a[k].value) if 0 <= a[k].age < 1500 else "--") for k in scale.AIM)
                print("ECU: key %s, %s, %d requests/s, %d handshakes | logger: %s" % (
                    "on" if e["key"] else "off", "being read" if e["diag"] else "not in diagnostic mode", e["req"] - last, e["hs"], reads))
                last = e["req"]
        except KeyboardInterrupt:
            return 0


def do_aim(args):
    """Every byte from the box's AiM terminal as it arrives, and how it stands against AiM's own table."""
    from . import aim
    with Session(args.rig, args.box if args.pattern else "none", args.log) as (rig, box):
        if args.pattern:
            if not box:
                raise LinkError("The test pattern is asked for over the box's own port (J5), and that was not found.")
            rig.key("off")
            box.bench(True)
            box.aim_pattern(True)
            print("The box is sending its test pattern.")
        rig.raw_feed(True)
        monitor, began, kept = aim.Monitor(), None, time.monotonic()
        try:
            while True:
                rig.link.listen(0.3)
                for ms, data in rig.take_raw():
                    began = ms if began is None else began
                    for kind, some in monitor.feed(data, ms):
                        print("%8.3f  %s" % ((ms - began) / 1000, aim.explain(some) if kind == "packet" else some.hex(" ").upper() + "   NOT PART OF A PACKET"))
                if args.pattern and time.monotonic() - kept > 30:         # bench mode ends by itself if nothing is said to it
                    box.aim_pattern(True)
                    kept = time.monotonic()
        except KeyboardInterrupt:
            pass
        finally:
            rig.raw_feed(False)
        print("\n%-4s %-28s %-15s %-12s %-8s %-6s %s" % ("Ch", "AiM's name", "Last packet", "Reading", "Seen", "AiM", ""))
        for ch, name, last, reading, hz, spec_hz, good, words in monitor.rows():
            if good is not None:
                print("%-4d %-28s %-15s %-12s %-8s %-6s %s" % (ch, name, last, reading, hz, spec_hz, words))
        print("\n" + monitor.summary())
    return 0


def do_wiring(args):
    """Tells the rig how its breadboard is built, or records its outputs as measured."""
    with Session(args.rig, "none", args.log) as (rig, _):
        info = rig.id()
        if args.measure:
            low, high = settings.MEASURE_CODES
            for n in (1, 2):
                rig.dac(**{("one", "two")[n - 1]: low})
            input("Both outputs are at their low setting. Measure one with a meter, then press Enter. ")
            a = float(input("  millivolts: "))
            rig.dac(one=high, two=high)
            b = float(input("Now at the high setting. millivolts: "))
            rig.dac(one=0, two=0)
            kept = settings.load().get("dac", {})
            kept[info["mac"]] = [a, b]
            settings.save(dac=kept)
            print("Kept: %.0f mV and %.0f mV. Full scale works out at %.0f mV." % (a, b, a + (255 - low) * (b - a) / (high - low)))
            return 0
        parts = [w for w in ("k=" + args.k if args.k else "", "aim=" + args.aim if args.aim else "") if w]
        if parts:
            said = rig.link.ask("@wire " + " ".join(parts), seconds=4)
            print("The rig now takes K through %s and AiM %s. It has restarted." % (
                "a line driver chip" if said["k"] == "chip" else "a transistor", "through an RS-232 chip" if said["aim"] == "chip" else "straight from RS-232"))
        else:
            print("K through %s, AiM %s." % ("a line driver chip" if info["k"] == "chip" else "a transistor",
                                                    "through an RS-232 chip" if info["aim"] == "chip" else "straight from RS-232"))
    return 0


def parser():
    p = argparse.ArgumentParser(prog="16M-Rig-Tool", description="Tests a 16M daughter box against the breadboard rig. With no arguments, opens a window.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("ports", help="list serial ports").set_defaults(run=do_ports)
    f = sub.add_parser("flash", help="write the rig's firmware to an ESP32 dev board")
    f.set_defaults(run=do_flash)
    t = sub.add_parser("test", help="run the checks")
    t.add_argument("--auto", action="store_true", help="only the checks that need nobody")
    t.add_argument("--only", metavar="CHECKS", help="some of them, for instance --only find,aim,values")
    t.add_argument("--list", action="store_true", help="list the checks and their names for --only")
    t.add_argument("--report", help="save the results to this file or folder")
    t.add_argument("--box", help="the box's own serial port (J5), for the checks that use it; found by itself if left out")
    t.set_defaults(run=do_test)
    s = sub.add_parser("set", help="make the rig an ECU with these readings, and leave it so")
    for name, what in (("rpm", "engine speed"), ("throttle", "degrees"), ("water", "deg C"), ("air", "deg C"), ("battery", "volts"),
                       ("wb1", "wideband 1, volts"), ("wb2", "wideband 2, volts")):
        s.add_argument("--" + name, type=float, help=what)
    s.add_argument("--key-off", action="store_true", help="ECU off")
    s.add_argument("--mute", action="store_true", help="the ECU answers nothing")
    s.add_argument("--noise", action="store_true", help="every byte is answered with FFh")
    s.add_argument("--drop", type=int, default=0, metavar="PERCENT", help="this share of requests gets no answer")
    s.set_defaults(run=do_set)
    w = sub.add_parser("watch", help="show what the rig sees, once a second")
    w.set_defaults(run=do_watch)
    a = sub.add_parser("aim", help="show every byte from the AiM terminal, checked against AiM's table")
    a.add_argument("--pattern", action="store_true", help="have the box send its test pattern, over its own port (J5)")
    a.add_argument("--box", help="the box's own serial port; found by itself if left out")
    a.set_defaults(run=do_aim)
    g = sub.add_parser("wiring", help="how the breadboard is built")
    g.add_argument("--k", choices=("npn", "chip"), help="K through a transistor, or through a line driver chip")
    g.add_argument("--aim", choices=("direct", "chip"), help="AiM straight from RS-232, or through a MAX3232")
    g.add_argument("--measure", action="store_true", help="record the wideband outputs as a meter reads them")
    g.set_defaults(run=do_wiring)
    for x in (f, t, s, w, a, g):
        x.add_argument("--rig", help="the rig's port, COM5 for instance; found by itself if left out")
        x.add_argument("--verbose", action="store_true", help="show the log as well as saving it")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if not args.command:
        from .gui import main as window
        return window()
    if args.command == "ports" or getattr(args, "list", False):
        return args.run(args)
    args.log = Journal(print if args.verbose else lambda line: None)
    try:
        return args.run(args)
    except (LinkError, NotFirmware, OSError) as e:
        args.log("! %s" % e)
        print("\n" + str(e), file=sys.stderr)
        return 2
    except (Cancelled, KeyboardInterrupt):
        print("\nStopped.")
        return 3
    finally:
        if args.log.path:
            print("Log: %s" % args.log.path)
        args.log.close()
