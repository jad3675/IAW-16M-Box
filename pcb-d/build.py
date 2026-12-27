"""Builds everything from design.py: schematic, board, routing, checks, order files.
The router does not give the same answer twice, and now and then leaves a connection or
crowds a solder jumper. This runs it until KiCad's rule check passes, five tries at most."""
import json, subprocess, sys
HERE = sys.path[0]


def run(*a):
    subprocess.run(a, cwd=HERE, check=True)


def drc():
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", "/tmp/boxd-drc.json",
                    f"{HERE}/box.kicad_pcb"], capture_output=True)
    d = json.load(open("/tmp/boxd-drc.json"))
    errors = [v for v in d["violations"] if v["severity"] == "error"]
    return errors, d["unconnected_items"]


run("python3", "symbols.py")
run("python3", "footprints.py")
run("python3", "make_sch.py")
for attempt in range(1, 6):
    run("python3", "make_pcb.py")
    if subprocess.run(["python3", "route.py", *sys.argv[1:]], cwd=HERE).returncode:
        print(f"try {attempt}: the router gave up")
        continue
    run("python3", "tidy.py")
    errors, open_ = drc()
    print(f"try {attempt}: {len(errors)} rule errors, {len(open_)} unconnected")
    if not errors and not open_:
        break
else:
    sys.exit("the router did not finish cleanly in five tries")
run("python3", "make_bom.py")
run("python3", "make_jlc.py")
