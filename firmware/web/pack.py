"""Gathers and compresses the wifi pages before the firmware is built, by PlatformIO or by hand:
python web/pack.py, from firmware/. The log viewer and the chip reader are the app's own, from the submodule."""
import gzip
import os
import re
import sys
from pathlib import Path

try:
    Import("env")                                                   # noqa: F821  run by PlatformIO
    ROOT = Path(env["PROJECT_DIR"])                                 # noqa: F821
except NameError:
    ROOT = Path(__file__).resolve().parent.parent
WEB, OUT = ROOT / "web", ROOT / "web" / "built"
APP = Path(os.environ.get("M16_APP") or ROOT.parent / "app") / "docs"

# The box has no internet, so no road map: this stands in for the map library and does nothing.
NO_MAP = "<script>window.L=new Proxy(function(){},{get:(t,k)=>k===Symbol.toPrimitive?()=>0:window.L,apply:()=>window.L});</script>"


def viewer():
    """The viewer as one page, without its fonts and map library."""
    html = (APP / "index.html").read_text(encoding="utf-8")
    css = re.sub(r"@font-face \{.*?\}\n?", "", (APP / "viewer.css").read_text(encoding="utf-8"))

    def swap(text, old, new):
        if text.count(old) != 1:
            sys.exit("The app's log viewer has changed: expected one %r. See web/pack.py." % old)
        return text.replace(old, new)
    html = swap(html, '<link rel="stylesheet" href="vendor/leaflet/leaflet.css">\n', "")
    html = swap(html, '<link rel="stylesheet" href="viewer.css">', "<style>\n" + css + "</style>")
    html = swap(html, '<script src="vendor/leaflet/leaflet.js"></script>', NO_MAP)
    for name in ("log.js", "gear.js", "chip.js", "hc11.js", "ecu.js", "viewer.js"):
        code = (APP / name).read_text(encoding="utf-8")
        if "</script" in code:
            sys.exit(name + " would end its own script tag")
        html = swap(html, '<script src="%s"></script>' % name, "<script>\n" + code + "</script>")
    return html


def pack():
    if not (APP / "viewer.js").exists():
        sys.exit("The app is not at %s. Run: git submodule update --init" % APP.parent)
    OUT.mkdir(exist_ok=True)
    pages = {name: (WEB / name).read_text(encoding="utf-8") for name in ("index.html", "setup.html", "update.html", "m16.js", "app.js")}
    pages["chip.js"] = (APP / "chip.js").read_text(encoding="utf-8")
    pages["viewer.html"] = viewer()
    for name, text in pages.items():
        data = gzip.compress(text.encode("utf-8"), 9, mtime=0)
        path = OUT / (name + ".gz")
        if not path.exists() or path.read_bytes() != data:          # untouched if the same, so nothing is rebuilt for it
            path.write_bytes(data)
    return {name: (OUT / (name + ".gz")).stat().st_size for name in pages}


sizes = pack()
print("Wifi pages: %d bytes compressed (%s)" % (sum(sizes.values()), ", ".join("%s %d" % p for p in sizes.items())))
