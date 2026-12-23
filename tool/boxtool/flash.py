"""Writes the firmware to a board through its programming header, with Espressif's esptool."""
import contextlib
import time

import esptool
from esptool import cmds
from esptool.logger import TemplateLogger, log as esptool_log
from serial import SerialException, serial_for_url

from .link import Cancelled, LinkError, explain

class _Quiet(TemplateLogger):
    """Turns esptool's console output into our log lines and one progress figure."""

    def __init__(self, log, progress, cancelled):
        self.log, self.progress, self.cancelled = log, progress, cancelled
        self.done = 0      # parts finished, as a share of everything
        self.part = 0.0    # the current part's share
        self.noted = set()

    def print(self, *args, **kwargs):
        text = " ".join(str(a) for a in args).strip()
        if text.startswith("Device PID"):                  # on every try as well
            self.note(text)
        elif text and set(text) - set("._ ") and not text.startswith("Connecting"):
            self.log(text)

    def note(self, message):
        if not message.startswith("Pre-connection") and message not in self.noted:      # it repeats itself on every try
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


BOOT = "BOOT (SW2, next to the 6-pin header)"
RESET = "RESET (SW1, next to the 4-pin header)"


class _Ears:
    """Reads what the chip says as it starts, which tells whether the buttons did what they should."""

    def __init__(self, line, log):
        self.line, self.log = line, log
        self.bytes = 0                          # anything at all
        self.download = self.normal = False     # what the last start was
        self.blank = self.brownouts = 0
        self.partial, self.last, self.times = b"", None, 0

    def listen(self, seconds):
        """Returns early when a start by the RESET button or in download mode is heard."""
        self.download = self.normal = False
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.line.timeout = 0.05
            data = self.line.read(max(1, self.line.in_waiting))
            self.bytes += len(data)
            self.partial = (self.partial + data)[-4096:]
            while b"\n" in self.partial:
                raw, self.partial = self.partial.split(b"\n", 1)
                self._heard(raw.decode("ascii", "replace").strip("\r\x00 "))
            if self.download or self.normal:
                return

    def _heard(self, text):
        if not text:
            return
        if text == self.last:                   # a blank chip says the same thing for ever
            self.times += 1
        else:
            self.flush()
            self.last = text
            self.log("< " + text)
        self.blank += "invalid header: 0xffffffff" in text
        self.brownouts += "BROWN_OUT" in text or "Brownout" in text
        if "DOWNLOAD" in text or "UART_BOOT" in text or "waiting for download" in text:
            self.download = True
        elif "FLASH_BOOT" in text and "POWERON_RESET" in text:      # the button; a blank chip's own restarts say otherwise
            self.normal = True

    def flush(self):
        if self.times:
            self.log("  (that line %d more times)" % self.times)
        self.times = 0


def _find(port, say, log, tick, cancelled, seconds, lead):
    """Talks the person through the buttons and returns the chip's own loader once it answers."""
    # One open port for the whole wait: Windows will not let the next try have it while the last still does.
    line = serial_for_url(port, 115200, do_not_open=True)
    line.dtr = line.rts = False
    line.open()
    log("Opened %s at 115200 baud, DTR and RTS off" % port)
    ears = _Ears(line, log)
    tries = 0

    def attempt():
        nonlocal tries
        tries += 1
        line.close = lambda: None               # esptool shuts the port after a failed try, and words from the board would be lost
        try:
            chip = cmds.detect_chip(line, 115200, "no-reset", False, 1)
        except esptool.FatalError as e:         # nobody there yet
            log("Try %d: no answer (%s)" % (tries, str(e).splitlines()[0]))
            return None
        finally:
            del line.close
        log("Try %d: the chip's loader answers" % tries)
        return chip

    def wait(length):
        """True as soon as there is something to act on."""
        end = time.monotonic() + length
        while time.monotonic() < end:
            if cancelled():
                raise Cancelled()
            left = end - time.monotonic()
            tick("%d" % (left + 1) if length == lead else "listening")
            ears.listen(min(0.2, max(0.01, left)))
            if ears.download or ears.normal:
                return True
        return False

    try:
        say("Looking for the board.")
        chip = attempt()                        # the buttons may have been done already
        if chip:
            return chip
        say("Press %s and KEEP IT DOWN.\n\nNext you will tap RESET with your other hand." % BOOT, "1 of 3: hold BOOT")
        heard = wait(lead)
        tap = "Still holding BOOT, tap %s once.\n\nTake your time. It waits for you." % RESET
        if not heard:
            say(tap, "2 of 3: tap RESET")
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ears.download:
                log("The chip says it is in download mode")
                say("Got it. Let go of BOOT.", "3 of 3: let go")
                for _ in range(4):
                    chip = attempt()
                    if chip:
                        return chip
                raise LinkError("The board is in download mode and I can hear it, but it does not hear me. Check the wire "
                                "from the adapter's TXD to J5 pin 3, and that both ends are pushed home.")
            if ears.normal:
                log("The chip restarted, but not into download mode")
                say("It restarted, but BOOT was not down at that moment.\n\nPress BOOT and keep it down, then tap RESET.",
                    "Nearly: hold BOOT, tap RESET")
            if not wait(5):
                chip = attempt()                # in case the wire back from the board is the one that is off, or a word was missed
                if chip:
                    return chip
        if ears.brownouts:
            raise LinkError("The board keeps losing power as it starts. Check the 12 V supply and that it can give 1 A.")
        if not ears.bytes:
            raise LinkError("Not one byte came from the board. Check the 12 V is on (TP5 reads 3.3 V), GND to J5 pin 1, "
                            "and the adapter's RXD to J5 pin 2. Swapped TXD and RXD look like this too.")
        raise LinkError("The board can be heard, but it never went into download mode. BOOT has to be down before RESET "
                        "is tapped and until after it is let go.")
    except BaseException:
        line.close()
        raise
    finally:
        ears.flush()


def _restart(esp, log):
    """Has the chip's RTC watchdog reset it, which reads the BOOT pin afresh as the RESET button does. This
    adapter has no wire to the reset pin. Harmless if it does not take: the person is asked to tap RESET."""
    base = 0x3FF48000
    try:
        esp.write_reg(base + 0xA4, 0x50D83AA1)                                      # unlock
        esp.write_reg(base + 0x90, 150000)                                          # about a second of the slow clock
        esp.write_reg(base + 0xA0, 1 << 31)                                         # count from now
        esp.write_reg(base + 0x8C, 1 << 31 | 4 << 28 | 7 << 14 | 7 << 11)           # on; then reset everything
        esp.write_reg(base + 0xA4, 0)
        log("Asked the chip to restart itself")
    except Exception as e:
        log("The chip did not take the restart: %s" % e)


def flash(port, firmware, log=print, say=lambda text, title="": print(text), progress=lambda f: None,
          tick=lambda words: None, cancelled=lambda: False, erase=False, baud=460800, wait=120, lead=4):
    """Returns {"chip", "mac", "flash"}. The board restarts by itself, or failing that waits for a tap of RESET."""
    # esptool keeps one logger object and takes only the class from what it is given, so the values follow separately
    settings = vars(_Quiet(log, progress, cancelled))
    quiet = esptool_log
    quiet.set_logger(_Quiet(log, progress, cancelled))
    vars(quiet).update(settings)
    esp = None
    try:
        log("Firmware %s, %d bytes in %d parts, to go at %d baud" % (firmware.version, firmware.size, len(firmware.parts), baud))
        esp = _find(port, say, log, tick, cancelled, wait, lead)
        tick("")
        if esp.CHIP_NAME != "ESP32":
            raise LinkError("That is an %s, not this board's ESP32." % esp.CHIP_NAME)
        found = {"chip": esp.get_chip_description(), "mac": "".join("%02X" % b for b in esp.read_mac())}
        log("Chip: %s, MAC %s, crystal %s MHz" % (found["chip"], found["mac"], esp.get_crystal_freq()))
        log("Features: " + ", ".join(esp.get_chip_features()))
        say("Board found: %s. Writing version %s.\n\nHands off both buttons." % (found["chip"], firmware.version))
        esp = cmds.run_stub(esp)
        try:
            esp.change_baud(baud)
        except Exception:
            raise LinkError("The adapter cannot do %d baud. Try again at a lower speed." % baud)
        cmds.attach_flash(esp)
        found["flash"] = cmds.detect_flash_size(esp)
        log("Flash: %s, ID %06X" % (found["flash"], esp.flash_id()))
        if found["flash"] != "4MB":
            raise LinkError("The board's flash reads as %s, where it should be 4MB." % found["flash"])
        if erase:
            say("Erasing everything first: code, name, paired phones and calibration.")
            cmds.erase_flash(esp)
        for address, data in firmware.parts:
            quiet.part = len(data) / firmware.size
            log("Writing %d bytes at 0x%05X" % (len(data), address))
            began = time.monotonic()
            # compares the flash's own checksum with the file's when it is done, and raises if they differ
            cmds.write_flash(esp, [(address, data)], flash_size="keep")
            quiet.done += quiet.part
            log("Written and checked at 0x%05X in %.1f s" % (address, time.monotonic() - began))
        progress(1.0)
        _restart(esp, log)
        return found
    except (SerialException, OSError) as e:
        raise LinkError(explain(e)) from e
    except esptool.FatalError as e:
        raise LinkError("Writing failed: %s" % e) from e
    finally:
        with contextlib.suppress(Exception):
            esp._port.close()
