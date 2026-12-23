"""The record of a session: every line, timed, in a file from the start, and most of them on screen."""
import collections
import os
import platform
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

from . import __version__

KEEP = 50       # files


def folder():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "16M Box Tool" / "logs"


class Journal:
    """Call it with a line. "> " starts one sent to the board, "< " one from it, anything else is the tool's own."""

    def __init__(self, show=lambda line: None, where=None):
        self.show, self.path, self.file = show, None, None
        self.recent = collections.deque(maxlen=4)
        try:
            where = Path(where or folder())
            where.mkdir(parents=True, exist_ok=True)
            for old in sorted(where.glob("16m_box_*.log"))[:-KEEP + 1]:
                old.unlink(missing_ok=True)
            path = where / datetime.now().strftime("16m_box_%Y%m%d_%H%M%S.log")
            self.file = open(path, "a", encoding="utf-8", buffering=1)      # each line is on disk as it is written
            self.path = path
        except OSError:
            pass                                                            # no file is no reason not to work
        self("16M Box Tool %s, Python %s, %s" % (__version__, platform.python_version(), platform.platform()))

    def __call__(self, line):
        line = "%s  %s" % (datetime.now().strftime("%H:%M:%S.%f")[:-3], line)
        if self.file:
            try:
                self.file.write(line + "\n")
            except (OSError, ValueError):
                self.file = None
        if not self._poll(line[14:]):
            self.show(line)

    def _poll(self, line):
        """True for a question asked over and over, as the LED and wideband steps do. Those go to the file alone."""
        if not re.match(r"[<>] .*@(adc|button|led|low|high|line)\b", line):
            return False
        shape = re.sub(r"-?\d+|\bo(n|ff)\b|\b(low|high)\b", "#", line)
        seen = shape in self.recent
        self.recent.append(shape)
        return seen

    def error(self):
        """The exception being handled, in full to the file."""
        for line in traceback.format_exc().rstrip().splitlines():
            self("! " + line)

    def close(self):
        if self.file:
            self.file.close()
            self.file = None


def reveal(path):
    """Opens the folder with the file picked out, where the system can."""
    import subprocess
    if sys.platform == "win32":
        subprocess.Popen('explorer /select,"%s"' % path)
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent)])
