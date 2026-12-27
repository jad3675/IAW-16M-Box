"""The record of a session: every line, timed, in a file from the start."""
import platform
from datetime import datetime

from . import __version__
from .settings import folder

KEEP = 30       # files


class Journal:
    """Call it with a line. "r> " and "r< " are to and from the rig, "b> " and "b< " the box."""

    def __init__(self, show=lambda line: None):
        self.show, self.path, self.file = show, None, None
        try:
            where = folder() / "logs"
            where.mkdir(parents=True, exist_ok=True)
            for old in sorted(where.glob("16m_rig_*.log"))[:-KEEP + 1]:
                old.unlink(missing_ok=True)
            path = where / datetime.now().strftime("16m_rig_%Y%m%d_%H%M%S.log")
            self.file = open(path, "a", encoding="utf-8", buffering=1)
            self.path = path
        except OSError:
            pass
        self("16M Rig Tool %s, Python %s, %s" % (__version__, platform.python_version(), platform.platform()))

    def __call__(self, line):
        line = "%s  %s" % (datetime.now().strftime("%H:%M:%S.%f")[:-3], line)
        if self.file:
            try:
                self.file.write(line + "\n")
            except (OSError, ValueError):
                self.file = None
        self.show(line)

    def close(self):
        if self.file:
            self.file.close()
            self.file = None
