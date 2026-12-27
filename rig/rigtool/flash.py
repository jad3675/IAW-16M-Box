"""Writes the rig's firmware to an ESP32 dev board over its USB port, with Espressif's esptool.
A dev board puts itself into download mode and restarts by itself, so there are no buttons to hold."""
import contextlib
import os
import time

import esptool
from esptool import cmds
from esptool.logger import TemplateLogger, log as esptool_log
from serial import SerialException

from .link import Cancelled, LinkError, explain


class _Quiet(TemplateLogger):
    """Turns esptool's console output into our log lines and one progress figure."""

    def __init__(self, log, progress, cancelled):
        self.log, self.progress, self.cancelled = log, progress, cancelled
        self.done = 0
        self.part = 0.0
        self.noted = set()

    def print(self, *args, **kwargs):
        text = " ".join(str(a) for a in args).strip()
        if text and set(text) - set("._ ") and not text.startswith("Connecting"):
            self.log(text)

    def note(self, message):
        if message not in self.noted:
            self.noted.add(message)
            self.log(message)

    def warning(self, message): self.note("Warning: " + message)
    def error(self, message): self.log("Error: " + message)
    def stage(self, finish=False): pass
    def set_verbosity(self, verbosity): pass

    def progress_bar(self, cur_iter, total_iters, prefix="", suffix="", bar_length=30):
        if self.cancelled():
            raise Cancelled()
        self.progress(min(1.0, self.done + self.part * cur_iter / max(1, total_iters)))


def flash(port, firmware, log=print, progress=lambda f: None, cancelled=lambda: False, baud=460800):
    """Returns {"chip", "mac"}. The board restarts into the new firmware."""
    settings = vars(_Quiet(log, progress, cancelled))
    quiet = esptool_log
    quiet.set_logger(_Quiet(log, progress, cancelled))
    vars(quiet).update(settings)       # esptool takes only the class from what it is given
    esp = None
    try:
        log("Rig firmware %s, %d bytes, to %s" % (firmware.version, firmware.size, port))
        # RIGTOOL_RESET=no-reset is for a board that is already in download mode, an emulated one for instance
        mode = os.environ.get("RIGTOOL_RESET", "default-reset")
        try:
            esp = cmds.detect_chip(port, 115200, mode, False, 5)
        except esptool.FatalError as e:
            raise LinkError("No ESP32 answered on %s. If the board has a BOOT button, hold it while this starts. (%s)" % (port, str(e).splitlines()[0]))
        if esp.CHIP_NAME != "ESP32":
            raise LinkError("That is an %s. The rig wants a plain ESP32 (a WROOM-32 dev board): it uses the two DAC pins, which the others lack." % esp.CHIP_NAME)
        found = {"chip": esp.get_chip_description(), "mac": "".join("%02X" % b for b in esp.read_mac())}
        log("Chip: %s, MAC %s" % (found["chip"], found["mac"]))
        esp = cmds.run_stub(esp)
        if mode == "default-reset":
            with contextlib.suppress(Exception):
                esp.change_baud(baud)
        cmds.attach_flash(esp)
        for address, data in firmware.parts:
            quiet.part = len(data) / firmware.size
            began = time.monotonic()
            cmds.write_flash(esp, [(address, data)], flash_size="keep")     # checks the flash's checksum against the file's
            quiet.done += quiet.part
            log("Written and checked at 0x%05X in %.1f s" % (address, time.monotonic() - began))
        progress(1.0)
        cmds.reset_chip(esp, "hard-reset")
        return found
    except (SerialException, OSError) as e:
        raise LinkError(explain(e)) from e
    except esptool.FatalError as e:
        raise LinkError("Writing failed: %s" % e) from e
    finally:
        with contextlib.suppress(Exception):
            esp._port.close()
