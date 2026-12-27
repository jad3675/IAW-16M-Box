"""Opening the rig, and the box's own port beside it if there is one. Shared by the command line and the window."""
from .box import Box
from .link import Link, LinkError, askable
from .rig import Rig


def find(log=lambda line: None):
    """Asks every USB serial port what it is. (rig's port or None, box's port or None)."""
    rig = box = None
    for device in askable():
        try:
            with Link(device, "port", log) as link:
                link.listen(0.2)
                try:
                    link.ask("@id", seconds=0.8, tries=2)
                    rig = rig or device
                    continue
                except LinkError:
                    pass
                try:
                    link.ask("@info", seconds=0.8, tries=1)
                    box = box or device
                except LinkError:
                    pass
        except LinkError:
            pass
    return rig, box


class Session:
    """with Session(rig_port, box_port, log) as (rig, box): ...  Either port may be None to look for it."""

    def __init__(self, rig_port=None, box_port=None, log=lambda line: None, cancelled=lambda: False):
        if not rig_port:
            found_rig, found_box = find(log)
            rig_port, box_port = found_rig, box_port or found_box
            if not rig_port:
                raise LinkError("No rig found on any serial port. Is its USB cable in, and has it been flashed?")
        self.rig = Rig(rig_port, log, cancelled)
        self.box = None
        try:
            if box_port and box_port != "none":
                self.box = Box(box_port, log, cancelled)
        except LinkError:
            self.rig.close()
            raise

    def __enter__(self):
        return self.rig, self.box

    def __exit__(self, *_):
        if self.box:
            self.box.close()
        self.rig.close()

