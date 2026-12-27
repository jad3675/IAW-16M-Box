"""Packs the rig's control program and the rig's firmware into one Windows exe:

    pio run -d firmware        builds the rig's firmware
    python build.py            gathers it into firmware-built/ and makes dist/16M-Rig-Tool.exe
    python build.py --gather   only gathers, which is enough to run "python -m rigtool" with flashing

Needs: pip install -r requirements.txt pyinstaller
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILT = HERE / "firmware" / ".pio" / "build" / "rig"


def gather():
    target = HERE / "firmware-built"
    target.mkdir(exist_ok=True)
    for name in ("bootloader.bin", "partitions.bin", "firmware.bin"):
        shutil.copy(BUILT / name, target / name)
    home = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
    shutil.copy(home / "packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin", target)


def pack():
    import PyInstaller.__main__ as pyinstaller
    pyinstaller.run([
        str(HERE / "rigtool" / "__main__.py"), "--name", "16M-Rig-Tool", "--onefile", "--noconfirm", "--clean",
        # A console program, so commands work in a terminal; its console is hidden when Explorer started it.
        "--console", "--hide-console", "hide-early",
        "--paths", str(HERE), "--add-data", str(HERE / "firmware-built") + os.pathsep + "firmware-built",
        "--collect-data", "esptool", "--collect-submodules", "esptool.targets", "--collect-submodules", "serial",
        "--distpath", str(HERE / "dist"), "--workpath", str(HERE / "build"), "--specpath", str(HERE / "build"),
    ])


if __name__ == "__main__":
    gather()
    if "--gather" not in sys.argv:
        pack()
