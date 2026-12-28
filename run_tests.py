"""Every test that needs no hardware: python run_tests.py [--quick] [--full-rig]"""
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


def extra():
    """What a rev D board adds (GPS sentences, gear, ride log, spare inputs, the AiM additions), on a
    desk; then the gear and the ride file against the log viewer's own JavaScript, if node is here."""
    compiler = next((c for c in (os.environ.get("CXX"), "c++", "g++", "clang++") if c and shutil.which(c)), None)
    if not compiler:
        print("\n== rev D parts\n-- rev D parts: FAILED, no C++ compiler on the path")
        return False
    exe = HERE / "firmware" / ("extra-test.exe" if WINDOWS else "extra-test")
    ok = (run("rev D parts: build", compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-I", "lib/m16box", "host/extra_test.cpp", "-o", exe, cwd=HERE / "firmware")
          and run("rev D parts: desk tests", exe))
    docs = HERE / "app" / "docs"
    if not ok or not shutil.which("node") or not (docs / "gear.js").exists():
        if ok:
            print("-- rev D parts against the log viewer: skipped, %s" % ("node is not installed" if not shutil.which("node") else "the app submodule is not here"))
        return ok
    return run("rev D parts against the log viewer", "node", HERE / "firmware" / "host" / "viewer_check.js", exe, docs)


def rig():
    """The breadboard test rig: its ECU against the box's engine in simulated time, then its control
    program against the two of them on a pretend wire in real time. All of it with --full-rig, which
    takes about four minutes; otherwise the shorter half."""
    compiler = next((c for c in (os.environ.get("CXX"), "c++", "g++", "clang++") if c and shutil.which(c)), None)
    if not compiler or WINDOWS:          # rig-desk speaks through POSIX sockets
        print("\n== rig\n-- rig: skipped, %s" % ("it is built for Linux and macOS" if WINDOWS else "no C++ compiler on the path"))
        return not WINDOWS
    fw = HERE / "rig" / "firmware"
    common = ["-std=c++17", "-O2", "-Wall", "-pthread", "-I", "lib/rig", "-I", "../../firmware/lib/m16box", "../../firmware/lib/m16box/m16_box.cpp"]
    return (run("rig: build", compiler, *common, "host/rig_host.cpp", "-o", "rig-host", cwd=fw)
            and run("rig: its ECU against the box's engine", fw / "rig-host")
            and run("rig: build the desk bench", compiler, *common, "host/rig_desk.cpp", "-o", "rig-desk", cwd=fw)
            and run("rig: control program", sys.executable, "-m", "unittest", cwd=HERE / "rig", RIG_DESK=str(fw / "rig-desk"),
                    M16BOX_HOST=str(HERE / "firmware" / "m16box-host"), RIG_FULL="1" if "--full-rig" in sys.argv else "0"))


def main():
    results = [engine(), extra(), rig(),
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
