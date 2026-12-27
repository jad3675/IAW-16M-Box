"""One run's results as a text file worth keeping."""
from datetime import datetime

from .checks import CHECKS, FAIL, NOT_RUN, SKIP, Result


def complete(results):
    """The results in the usual order, with what was not run put in as that."""
    by_title = {r.title: r for r in results}
    usual = [by_title.pop(c.title, None) or Result(c.title, NOT_RUN, at="") for c in CHECKS]
    return usual + list(by_title.values())


def verdict(results):
    failed = sum(r.outcome == FAIL for r in results)
    skipped = sum(r.outcome in (SKIP, NOT_RUN) for r in results)
    if failed:
        return "%d failed" % failed + (", %d not done" % skipped if skipped else "")
    return "all passed" if not skipped else "nothing failed, %d not done" % skipped


def text(results, rig, box, tool_version):
    results = complete(results)
    head = ["16M Box on the test rig", datetime.now().strftime("%Y-%m-%d %H:%M"),
            "Box: " + ("firmware %s, MAC %s" % (box.get("version", "?"), box.get("mac", "?")) if box else "its own port was not connected, so its version is not known"),
            "Rig: firmware %s, MAC %s, tool %s" % (rig.get("rig", "?"), rig.get("mac", "?"), tool_version), ""]
    width = max([len(r.title) for r in results] or [0])
    rows = ["%-*s  %-7s  %-16s  %s" % (width, r.title, r.outcome, r.at, r.detail) for r in results]
    return "\n".join(head + [r.rstrip() for r in rows] + ["", "Result: " + verdict(results), ""])


def file_name(box):
    return "16m_rig_%s_%s.txt" % (box.get("mac", "box"), datetime.now().strftime("%Y%m%d_%H%M"))
