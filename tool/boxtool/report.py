"""One board's results as a text file worth keeping."""
from datetime import datetime

from .checks import CHECKS, FAIL, NOT_RUN, SKIP, Result


def complete(results):
    """The results in the usual order, with what was not run put in as that. A rev D board's own
    checks are only there if they were run: on a rev B they are not missing, there is nothing to check."""
    by_title = {r.title: r for r in results}
    usual = [by_title.pop(c.title, None) or (None if c.rev_d else Result(c.title, NOT_RUN, at="")) for c in CHECKS]
    usual = [r for r in usual if r]
    return usual + list(by_title.values())


def verdict(results):
    failed = sum(r.outcome == FAIL for r in results)
    skipped = sum(r.outcome in (SKIP, NOT_RUN) for r in results)
    if failed:
        return "%d failed" % failed + (", %d not done" % skipped if skipped else "")
    return "all passed" if not skipped else "nothing failed, %d not done" % skipped


def text(results, info, tool_version):
    results = complete(results)
    head = ["16M Box bench test", datetime.now().strftime("%Y-%m-%d %H:%M"),
            "MAC %s, firmware %s, tool %s" % (info.get("mac", "?"), info.get("version", "?"), tool_version), ""]
    width = max([len(r.title) for r in results] or [0])
    rows = ["%-*s  %-7s  %-16s  %s" % (width, r.title, r.outcome, r.at, r.detail) for r in results]
    return "\n".join(head + [r.rstrip() for r in rows] + ["", "Result: " + verdict(results), ""])


def file_name(info):
    return "16m_box_%s_%s.txt" % (info.get("mac", "unknown"), datetime.now().strftime("%Y%m%d_%H%M"))
