"""Every test that needs no hardware: python run_tests.py [--quick]"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path(os.environ.get("M16_APP", HERE / "app")).resolve()
WINDOWS = os.name == "nt"


def run(title, *command, cwd=HERE, **env):
    print("\n== " + title, flush=True)
    try:
        ok = subprocess.run([str(c) for c in command], cwd=cwd, env={**os.environ, **env}).returncode == 0
    except OSError as e:
        print(e)
        ok = False
    print("-- %s: %s" % (title, "ok" if ok else "FAILED"), flush=True)
    return ok


def engine():
    compiler = next((c for c in (os.environ.get("CXX"), "c++", "g++", "clang++") if c and shutil.which(c)), None)
    if not compiler:
        print("\n== engine\n-- engine: FAILED, no C++ compiler on the path")
        return False
    exe = HERE / "firmware" / ("m16box-host.exe" if WINDOWS else "m16box-host")
    return (run("engine: build", compiler, "-std=c++17", "-O2", "-Wall", "-I", "lib/m16box", "host/host_main.cpp",
                "lib/m16box/m16_box.cpp", "-o", exe, cwd=HERE / "firmware")
            and run("engine: selftest", exe, "--selftest"))


def main():
    results = [engine(),
               run("wifi pages", "node", "firmware/web/page.test.js", M16_APP=str(APP)),
               run("Windows tool", sys.executable, "-m", "unittest", cwd=HERE / "tool"),
               run("browser tool", "node", "tool/web/test/bench.test.js")]
    if "--quick" not in sys.argv:
        if not (APP / "gradlew").exists():
            print("\nThe app is not at %s. Run: git submodule update --init" % APP)
            results.append(False)
        else:
            # --rerun: Gradle does not know the firmware is an input, and would call an old pass good.
            # M16_BOX also makes a missing firmware or compiler a failure there, where it is otherwise a skip.
            results.append(run("both ends of the link", APP / ("gradlew.bat" if WINDOWS else "gradlew"),
                               ":core:test", "--rerun", "--tests", "*Box*", cwd=APP, M16_BOX=str(HERE)))
    print("\n" + ("All passed." if all(results) else "Something failed."))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
