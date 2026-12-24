"""Autoroutes box.kicad_pcb with Freerouting on three of the four layers, then pours copper:
ground on the top, the bottom and the first inner layer, 3.3 V on the second inner layer.
The first inner layer is kept free of tracks, so it stays one unbroken ground plane."""
import math, subprocess, sys
import pcbnew
from pcbnew import FromMM as mm
from make_pcb import L, W, AX, AY, PLACE
HERE = sys.path[0]
FR = sys.argv[1] if len(sys.argv) > 1 else "/home/claude/dl/fr/fr.jar"
PASSES = sys.argv[2] if len(sys.argv) > 2 else "60"
pcb = f"{HERE}/box.kicad_pcb"
b = pcbnew.LoadBoard(pcb)
CU = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)


def P(x, y):
    return pcbnew.VECTOR2I(mm(100 + x), mm(100 + y))


def lay(net, pts, layer, width):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(P(x1, y1)); t.SetEnd(P(x2, y2))
        t.SetLayer(layer); t.SetWidth(mm(width)); t.SetNet(net); t.SetLocked(True)
        b.Add(t)


def via(net, x, y, dia=0.6, drill=0.3):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(P(x, y))
    v.SetWidth(mm(dia))
    v.SetDrill(mm(drill)); v.SetNet(net); v.SetLocked(True)
    b.Add(v)


v33, gnd = b.FindNet("+3V3"), b.FindNet("GND")
mod_x = PLACE["U6"][0] - 8.75        # the module's left row of pins
# ADS1115 (0.5 mm pitch), as on rev B: ground pins 1 and 3 bracketed outside the pads to a via,
# VDD (pin 8) out through a via to C13 by the bottom layer.
def a(pts):
    return [(x + AX, y + AY) for x, y in pts]
lay(gnd, a([(37.8, 8.0), (36.7, 8.0), (36.7, 9.0), (37.8, 9.0)]), pcbnew.F_Cu, 0.3)
lay(gnd, a([(36.7, 8.5), (35.6, 8.5)]), pcbnew.F_Cu, 0.3)
via(gnd, 35.6 + AX, 8.5 + AY)
lay(v33, a([(42.2, 9.0), (43.7, 9.0)]), pcbnew.F_Cu, 0.3)
via(v33, 43.7 + AX, 9.0 + AY)
lay(v33, a([(43.7, 9.0), (43.7, 12.6)]), pcbnew.B_Cu, 0.3)
via(v33, 43.7 + AX, 12.6 + AY)
lay(v33, a([(43.7, 12.6), (40.95, 12.6)]), pcbnew.F_Cu, 0.3)
lay(gnd, a([(39.05, 12.6), (39.05, 14.4)]), pcbnew.F_Cu, 0.3)
via(gnd, 39.05 + AX, 14.4 + AY)
# GPS antenna line: receiver pad 11 -> blocking capacitor -> socket, straight and short
ux, uy = PLACE["U9"][:2]
rf, ant = b.FindNet("GPS_RF"), b.FindNet("GPS_ANT")
cx, cy = PLACE["C28"][:2]
jx = PLACE["J10"][0]
lay(rf, [(ux + 4.85, uy + 3.3), (cx - 0.775, cy)], pcbnew.F_Cu, 0.4)
lay(ant, [(cx + 0.775, cy), (jx - 1.05, cy)], pcbnew.F_Cu, 0.4)
# 3.3 V from the module's supply pin straight down to the 3.3 V plane, under the module
lay(v33, [(mod_x, 8.76), (mod_x + 1.9, 8.76)], pcbnew.F_Cu, 0.5)
via(v33, mod_x + 1.9, 8.76, 0.8, 0.4)

# Motion chip: the clock land is the middle one of three; bring it straight out to a via.
mx, my = PLACE["U10"][:2]
scl2 = b.FindNet("SCL2")
lay(scl2, [(mx, my - 0.91), (mx, my - 1.75)], pcbnew.F_Cu, 0.2)
via(scl2, mx, my - 1.75)
# LED: from the module's pin across to its resistor in the margin
rx, ry = PLACE["R2"][:2]
lay(b.FindNet("LED"), [(rx, ry - 0.91), (rx + 1.0, 21.46), (mod_x, 21.46)], pcbnew.F_Cu, 0.2)
# USB power: both VBUS pins of the socket to the diode, then 5 V up to the regulator and
# its output down to its capacitor and the jumper. The router kept leaving one of these.
jx7, jy7 = PLACE["J7"][0], PLACE["J7"][1] - 4.045
vbus, v5, v33u = b.FindNet("VBUS"), b.FindNet("V5"), b.FindNet("V33U")
dx4, dy4 = PLACE["D4"][:2]
lay(vbus, [(jx7 + 2.45, jy7 - 0.6), (jx7 + 2.45, jy7 - 1.5), (19.6, jy7 - 1.5), (19.6, dy4 + 2.0), (dx4, dy4 + 2.0)], pcbnew.F_Cu, 0.5)
lay(vbus, [(jx7 - 2.45, jy7 - 0.6), (jx7 - 2.45, jy7 - 1.6)], pcbnew.F_Cu, 0.3)
via(vbus, jx7 - 2.45, jy7 - 1.6)
lay(vbus, [(jx7 - 2.45, jy7 - 1.6), (18.6, jy7 - 1.6)], pcbnew.B_Cu, 0.5)
via(vbus, 18.6, jy7 - 1.5)
ux7, uy7 = PLACE["U7"][:2]
c20x, c20y = PLACE["C20"][:2]
lay(v5, [(dx4, dy4 - 2.0), (22.3, dy4 - 3.0), (22.3, uy7 - 2.4), (ux7 - 2.3, uy7 - 3.15)], pcbnew.F_Cu, 0.5)
lay(v5, [(c20x, c20y - 1.475), (22.3, c20y - 1.475)], pcbnew.F_Cu, 0.5)
c21x, c21y = PLACE["C21"][:2]
jp5x, jp5y = PLACE["JP5"][:2]
lay(v33u, [(ux7, uy7 + 3.15), (c21x, c21y - 1.475), (jp5x, jp5y - 0.65)], pcbnew.F_Cu, 0.5)
# keep the router off the first inner layer: a power layer in the router's file
b.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
pcbnew.ExportSpecctraDSN(b, "/tmp/boxc.dsn")
subprocess.run(["xvfb-run", "-a", "java", "-jar", FR, "-de", "/tmp/boxc.dsn", "-do", "/tmp/boxc.ses", "-mp", PASSES],
               stdout=open("/tmp/boxc-fr.log", "w"), stderr=subprocess.STDOUT, cwd="/tmp")
pcbnew.ImportSpecctraSES(b, "/tmp/boxc.ses")
on_plane = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK" and t.GetLayer() == pcbnew.In1_Cu]
print("tracks on the ground plane layer:", len(on_plane))


def stitch(b, gnd, pitch=4.0, keep=0.35):
    """GND vias on a grid, to tie the three ground pours together, wherever they fit on every layer."""
    zones = {z.GetLayer(): z for z in b.Zones() if not z.GetIsRuleArea()}
    placed = 0
    others = [t for t in b.GetTracks() if t.GetNetname() != "GND"]
    y = 2.0
    while y <= W - 2.0:
        x = 2.0
        while x <= L - 2.0:
            p = P(x, y)
            ring = [p] + [pcbnew.VECTOR2I(p.x + int(mm(0.3 + keep) * math.cos(t)), p.y + int(mm(0.3 + keep) * math.sin(t)))
                          for t in (i * math.pi / 6 for i in range(12))]
            ok = all(zones[l].GetFilledPolysList(l).Contains(q) for l in CU for q in ring)
            if ok:      # the 3.3 V plane hides 3.3 V tracks inside it: stay off every other net's copper
                for t in others:
                    if t.GetClass() == "PCB_VIA":
                        d = (t.GetPosition() - p).EuclideanNorm() - t.GetWidth(pcbnew.F_Cu) / 2
                    else:
                        d = pcbnew.SEG(t.GetStart(), t.GetEnd()).Distance(p) - t.GetWidth() / 2
                    if d < mm(0.3 + keep):
                        ok = False; break
            if ok:
                for f in b.GetFootprints():
                    for cl in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                        if f.GetCourtyard(cl).Collide(p, mm(0.5)):
                            ok = False
                    if not ok:
                        break
            if ok:
                v = pcbnew.PCB_VIA(b); v.SetPosition(p); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3)); v.SetNet(gnd)
                b.Add(v); placed += 1
            x += pitch
        y += pitch
    print("stitching vias", placed)


for layer in CU:
    z = pcbnew.ZONE(b)
    z.SetLayer(layer); z.SetNet(v33 if layer == pcbnew.In2_Cu else gnd)
    z.SetLocalClearance(mm(0.25)); z.SetMinThickness(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(mm(0.25)); z.SetThermalReliefSpokeWidth(mm(0.4))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline(); o.NewOutline()
    for x, y in ((0, 0), (L, 0), (L, W), (0, W)):
        o.Append(P(x, y))
    b.Add(z)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
stitch(b, gnd)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(pcb)
print("routed", len(b.GetTracks()), "track items")
