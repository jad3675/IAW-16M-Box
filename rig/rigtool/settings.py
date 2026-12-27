"""The few things worth remembering between runs: which ports, and the rig's outputs as measured."""
import json
import os
from pathlib import Path


def folder():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "16M Rig Tool"


def load():
    try:
        return json.loads((folder() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(**changes):
    kept = load()
    kept.update(changes)
    try:
        folder().mkdir(parents=True, exist_ok=True)
        (folder() / "settings.json").write_text(json.dumps(kept, indent=1), encoding="utf-8")
    except OSError:
        pass
    return kept


# The two DAC codes the outputs are measured at, for a meter. Far enough from the ends to be on the straight part.
MEASURE_CODES = (30, 220)


def dac_points(kept, mac):
    """((code, mV), (code, mV)) for this rig, or None if it has not been measured."""
    got = kept.get("dac", {}).get(mac)
    return tuple((c, mv) for c, mv in zip(MEASURE_CODES, got)) if got and len(got) == 2 and got[0] != got[1] else None
