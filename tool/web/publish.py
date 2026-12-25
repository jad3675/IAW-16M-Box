"""Copies the browser tool and the firmware it flashes into the garage site:  python publish.py ../../../IAW-16M-Site

Run gather.py first, after "pio run" and tool/build.py's gathering, so firmware/ here is the build to publish.
Writes assets/boxtool/ in the site, replacing what was there. The site's page for it is src/16m/box/tool.html."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("bench.js", "serial.js", "flash.js", "ui.js", "boxtool.css")

if __name__ == "__main__":
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "src" / "build.py").exists():
        sys.exit("Give the folder of the site repo.")
    if not (HERE / "firmware" / "manifest.json").exists():
        sys.exit("No firmware here yet. Run gather.py first.")
    target = Path(sys.argv[1]) / "assets" / "boxtool"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name in FILES:
        shutil.copy(HERE / name, target / name)
    shutil.copytree(HERE / "vendor", target / "vendor")
    shutil.copytree(HERE / "firmware", target / "firmware")
    print("firmware", json.loads((target / "firmware" / "manifest.json").read_text())["version"], "and the tool, in", target)
