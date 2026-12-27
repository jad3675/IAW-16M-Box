"""Takes off the odd track the router leaves ending in mid-air. It asks KiCad's own rule
check which tracks those are, removes them, refills the pours, and asks again until there
are none. Tracks laid by hand in route.py are locked and are never touched."""
import json, re, subprocess, sys
import pcbnew
HERE = sys.path[0]
PCB = f"{HERE}/box.kicad_pcb"


def dangling():
    subprocess.run(["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", "/tmp/boxd-tidy.json", PCB],
                   capture_output=True)
    out = []
    for v in json.load(open("/tmp/boxd-tidy.json"))["violations"]:
        if v["type"] == "track_dangling":
            i = v["items"][0]
            m = re.match(r"Track \[(.*?)\] on (\S+),", i["description"])
            out.append((m.group(1), m.group(2), i["pos"]["x"], i["pos"]["y"]))
    return out


total = 0
for _ in range(6):
    todo = dangling()
    if not todo:
        break
    b = pcbnew.LoadBoard(PCB)
    ends = [(t, t.GetNetname(), b.GetLayerName(t.GetLayer()), pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y),
             pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y))
            for t in b.GetTracks() if t.GetClass() == "PCB_TRACK" and not t.IsLocked()]
    kill = []
    for net, layer, x, y in todo:
        for t, tn, tl, x1, y1, x2, y2 in ends:
            if tn == net and tl == layer and t not in kill and (
                    abs(x1 - x) + abs(y1 - y) < 0.002 or abs(x2 - x) + abs(y2 - y) < 0.002):
                kill.append(t)
                break
    for t in kill:
        b.Remove(t)
    total += len(kill)
    if not kill:
        break
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
print("loose tracks removed:", total)
