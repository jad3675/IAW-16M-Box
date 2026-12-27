"""Builds box.kicad_pcb from design.py: places footprints, assigns nets, draws the outline.
Routing is done afterwards by route.py (Freerouting), then copper pours are added."""
import json, sys
import pcbnew
from pcbnew import FromMM as mm
from design import PARTS, FP, BOTTOM

HERE = sys.path[0]
W, L = 70.0, 96.0           # rev C was 50 x 94. The two headers stand side by side on the long edge.
OX, OY = 100.0, 100.0       # where the board sits on KiCad's page

# ref: (x, y, rotation). The module stands in the top left corner with its antenna along the
# top edge. Both headers are on the bottom edge (y = W), their flanges 2 mm apart: the
# accessory one on the left, the bike's on the right, under the power and K-line parts.
ACC_X, BIKE_X = 26.6, 73.4
PIN_LABELS = {
    "J20": "BIKE  1 +12V  2 GND  3 K  4 L  5 ECU GND  6 CAN H  7 CAN L  8 spare",
    "J21": ("ACC  1 WB1  2 WB1-  3 WB2  4 WB2-  5 GND  6 +5V  7 AIN1  8 AIN2  9 TEMP",
            "10 AiM  11 AiM GND  12 CAN H  13 CAN L  14 BUTTON"),
}
AX, AY = 15.0, 2.0          # the wideband block, moved from rev B's place
KX = -17.0                  # the K and L block
PLACE = {
    "U6": (13.2, 12.75, 0),
    # down the left edge beside the module: its decoupling, reset parts, LED
    "C10": (1.9, 8.2, 90), "C9": (1.9, 12.3, 270), "C11": (1.9, 16.4, 270), "R12": (1.9, 19.9, 90),
    "R2": (1.9, 23.4, 270), "D3": (1.9, 27.0, 90),
    # right of the module: pull-ups, the two buttons, automatic reset
    "R16": (24.7, 7.4, 0), "R15": (24.7, 9.5, 0), "R24": (28.5, 9.5, 0), "R13": (28.5, 7.4, 0),
    "SW1": (27.0, 14.5, 0), "SW2": (27.0, 21.5, 0),
    "Q2": (25.4, 27.4, 0), "Q1": (29.4, 27.4, 0), "R21": (33.1, 26.5, 0), "R20": (33.1, 28.6, 0),
    # below the module: USB-C on the left edge, the bridge above it, the USB regulator beside
    "J7": (3.9, 42.5, 270), "U8": (14.0, 33.2, 90), "C19": (6.8, 32.6, 270),
    "R22": (14.5, 40.65, 0), "R23": (14.5, 45.2, 0),
    "U7": (25.5, 34.2, 270), "D4": (22.5, 44.6, 270), "C20": (20.6, 36.0, 270), "C21": (25.6, 41.0, 270),
    "JP5": (28.6, 40.4, 270),
    # microSD slot on the top edge, the card going in from outside the board
    "J11": (44.5, 6.6, 0), "C31": (54.0, 1.7, 0), "C32": (54.4, 4.2, 0),
    "R32": (57.8, 1.7, 0), "R33": (61.5, 1.7, 0), "R34": (65.2, 1.7, 0), "R35": (68.9, 1.7, 0),
    # RS-232 for the AiM, below the card slot
    "U4": (42.7, 17.2, 90), "C16": (33.6, 14.5, 0), "C14": (33.6, 16.6, 0), "C15": (33.6, 18.7, 0),
    "C17": (33.6, 20.8, 0), "C18": (36.4, 15.4, 90),
    # ADC, with the dividers between it and the wideband terminals: rev B's arrangement
    "U3": (40.0 + AX, 9.0 + AY, 0), "C13": (40.0 + AX, 12.6 + AY, 180),
    "R5": (53.0 + AX, 4.5 + AY, 180), "R4": (58.0 + AX, 4.5 + AY, 180),
    "R7": (53.0 + AX, 7.5 + AY, 180), "R6": (58.0 + AX, 7.5 + AY, 180),
    "R9": (53.0 + AX, 10.5 + AY, 180), "R8": (58.0 + AX, 10.5 + AY, 180),
    "R11": (53.0 + AX, 13.5 + AY, 180), "R10": (58.0 + AX, 13.5 + AY, 180),
    "C5": (48.0 + AX, 6.0 + AY, 90), "C6": (48.0 + AX, 12.0 + AY, 90),
    "JP1": (63.0 + AX, 7.5 + AY, 0), "JP2": (63.0 + AX, 13.5 + AY, 0),
    # line drivers: L above, K below, each driver -> pull-up -> solder jumper -> terminal
    "U5": (72.0 + KX, 20.5, 0), "C8": (66.0 + KX, 21.5, 90), "C7": (78.0 + KX, 19.0, 90),
    "R3": (85.0 + KX, 21.5, 0), "JP4": (94.5 + KX, 21.5, 0),
    "U1": (72.0 + KX, 30.5, 0), "C4": (66.0 + KX, 31.5, 90), "C3": (78.0 + KX, 29.0, 90),
    "R1": (85.0 + KX, 31.5, 0), "JP3": (94.5 + KX, 31.5, 0),
    "F2": (72.0, 26.5, 0), "F3": (39.0, 51.3, 0),
    "R30": (49.0, 25.0, 0), "R31": (49.0, 27.1, 0), "C30": (44.5, 27.1, 0),
    # motion chip, near the middle of the board
    "U10": (39.5, 26.5, 0), "C25": (39.5, 23.0, 0), "C26": (39.5, 29.7, 180),
    "R28": (44.5, 22.4, 0), "R29": (44.5, 24.5, 0),
    # GPS receiver, bottom middle, antenna socket to its right
    "U9": (38.5, 42.2, 0), "C22": (31.3, 38.6, 90), "C23": (31.3, 44.4, 90),
    "Q3": (41.3, 34.4, 0), "R26": (36.6, 33.4, 0), "R27": (36.6, 35.5, 0),
    "C28": (46.0, 45.5, 0), "J10": (49.8, 45.5, 0), "L1": (46.8, 43.2, 270), "C27": (46.8, 40.1, 90),
    "C24": (48.9, 41.2, 90), "R25": (46.6, 37.4, 0),
    # power, bottom right: fuse, TVS, reverse diode, bulk capacitor, regulator
    "F1": (76.0, 39.2, 180), "D2": (67.0, 37.0, 180), "D1": (57.6, 38.3, 0), "C2": (52.4, 38.0, 90),
    "C1": (58.5, 45.1, 0), "U2": (68.5, 47.2, 0), "C12": (78.4, 45.4, 90),
    "H1": (92.0, 3.5, 0), "H2": (4.5, 60.0, 0),
    # the two headers
    "J21": (ACC_X, W, 0), "J20": (BIKE_X, W, 0),
    # between the headers: the 5 V regulator, its fuse, the CAN transceiver
    "U12": (47.5, 56.8, 0), "F4": (58.3, 56.0, 90),
    "C40": (45.6, 61.2, 0), "R42": (49.2, 61.2, 0), "C41": (53.4, 61.2, 0), "R40": (57.9, 61.2, 0),
    "U11": (52.0, 66.0, 0), "C42": (46.0, 65.0, 90), "JP6": (46.0, 68.4, 0),
    "R41": (58.0, 64.4, 90), "C43": (58.0, 67.9, 0),
    # right-hand column, where rev C's terminals were: the second ADC, its inputs, the button
    "U13": (88.0, 27.0, 0), "C44": (88.0, 23.6, 0),
    "R50": (83.6, 32.0, 0), "R51": (88.0, 32.0, 0), "C50": (92.4, 32.0, 0),
    "R52": (83.6, 34.6, 0), "R53": (88.0, 34.6, 0), "C51": (92.4, 34.6, 0),
    "R54": (83.6, 37.2, 0), "R55": (88.0, 37.2, 0), "C52": (92.4, 37.2, 0),
    "R56": (83.6, 39.8, 0), "R57": (88.0, 39.8, 0), "C53": (92.4, 39.8, 0),
    "R58": (83.6, 42.4, 0), "C54": (88.0, 42.4, 0),
    # bare pads on the underside
    "TP8": (6.0, 29.0, 0), "TP9": (9.0, 29.0, 0), "TP10": (12.0, 29.0, 0), "TP11": (15.0, 29.0, 0),
    "TP5": (18.0, 29.0, 0), "TP7": (21.0, 29.0, 0),
    "TP1": (64.0, 26.0, 0), "TP2": (61.0, 26.0, 0), "TP3": (58.0, 26.0, 0), "TP4": (55.0, 26.0, 0),
    "TP6": (52.0, 33.5, 0), "TP12": (33.6, 30.8, 0), "TP13": (90.0, 57.0, 0),
}
CLASSES = {  # name: (track, clearance, via dia, via drill)
    "Default": (0.2, 0.15, 0.6, 0.3),
    "Power": (0.5, 0.2, 0.8, 0.4),
    "Rail": (0.3, 0.15, 0.6, 0.3),    # 3.3 V and ground
    "Line": (0.4, 0.3, 0.8, 0.4),   # K and L carry battery voltage
}
NET_CLASS = ({n: "Power" for n in ("VIN_T", "VIN", "V12P", "VBUS", "V5", "V33U", "ECU_GND", "V5S")}
             | {n: "Rail" for n in ("+3V3", "GND", "V5_OUT", "AIM_GND")}
             | {n: "Line" for n in ("KLINE", "LLINE", "K_DRV", "L_DRV")})


def xy(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


def segment(board, layer, a, b, width=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(xy(*a)); s.SetEnd(xy(*b))
    s.SetLayer(layer); s.SetWidth(mm(width))
    board.Add(s)


def text(board, layer, s, x, y, size=1.2):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s); t.SetPosition(xy(x, y)); t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)
    return t


def rule_area(board, pts, name, layers, tracks=True, vias=True, pour=True):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True); z.SetZoneName(name)
    z.SetDoNotAllowTracks(tracks); z.SetDoNotAllowVias(vias); z.SetDoNotAllowCopperPour(pour)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    ls = pcbnew.LSET()
    for l in layers:
        ls.AddLayer(l)
    z.SetLayerSet(ls)
    o = z.Outline(); o.NewOutline()
    for p in pts:
        o.Append(xy(*p))
    board.Add(z)


def build(path):
    uuids = json.load(open(f"{HERE}/.uuids.json"))
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(4)
    bds = board.GetDesignSettings()
    ns = bds.m_NetSettings
    for name, (tw, cl, vd, vdr) in CLASSES.items():
        nc = ns.GetDefaultNetclass() if name == "Default" else pcbnew.NETCLASS(name)
        nc.SetTrackWidth(mm(tw)); nc.SetClearance(mm(cl)); nc.SetViaDiameter(mm(vd)); nc.SetViaDrill(mm(vdr))
        if name != "Default":
            ns.SetNetclass(name, nc)
    for net, cls in NET_CLASS.items():
        ns.SetNetclassPatternAssignment(net, cls)
    bds.m_CopperEdgeClearance = mm(0.5)

    nets = {}
    def net(name):
        if name not in nets:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            nets[name] = n
        return nets[name]

    for ref, (lib, val, fpname, pins, note) in PARTS.items():
        lib_name, fp_name = fpname.split(":")
        fp = pcbnew.FootprintLoad(f"{HERE}/box.pretty" if lib_name == "box" else f"{FP}/{lib_name}.pretty", fp_name)
        fp.SetFPID(pcbnew.LIB_ID(lib_name, fp_name))
        fp.SetReference(ref); fp.SetValue(val)
        x, y, rot = PLACE[ref]
        fp.SetPosition(xy(x, y))
        board.Add(fp)
        if ref in BOTTOM:
            fp.Flip(fp.GetPosition(), False)
        fp.SetOrientationDegrees(rot)
        fp.SetPath(pcbnew.KIID_PATH(f"/{uuids[ref]}"))
        ref_t = fp.Reference()
        ref_t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); ref_t.SetTextThickness(mm(0.12))
        if ref in ("JP3", "JP4", "SW1", "SW2", "J20", "J21") or ref in BOTTOM:      # these carry a plain-words label instead
            ref_t.SetVisible(False)
        for pad in fp.Pads():
            if ref == "U6" and pad.GetDrillSize().x and pad.GetDrillSize().x < mm(0.3):
                pad.SetDrillSize(pcbnew.VECTOR2I(mm(0.3), mm(0.3)))
            n = pins.get(pad.GetNumber())
            if n:
                pad.SetNet(net(n))

    corners = [(0, 0), (L, 0), (L, W), (0, W)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        segment(board, pcbnew.Edge_Cuts, a, b, 0.1)
    # Ten of the receiver's pads are underneath it and are not on this footprint. Nothing but
    # solder mask may face them: no copper at all on the top layer under the receiver's body.
    gx, gy = PLACE["U9"][:2]
    rule_area(board, [(gx - 3.7, gy - 4.9), (gx + 3.7, gy - 4.9), (gx + 3.7, gy + 4.9), (gx - 3.7, gy + 4.9)],
              "under the GPS receiver", [pcbnew.F_Cu])
    # no tracks or vias within 0.55 mm of the edge, on the layers the router uses
    for pts in ([(0, 0), (L, 0), (L, 0.55), (0, 0.55)], [(0, W - 0.55), (L, W - 0.55), (L, W), (0, W)],
                [(0, 0), (0.55, 0), (0.55, W), (0, W)], [(L - 0.55, 0), (L, 0), (L, W), (L - 0.55, W)]):
        rule_area(board, pts, "edge", [pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu], pour=False)
    text(board, pcbnew.F_SilkS, "16M box D", 87.0, 12.0, 1.5)
    text(board, pcbnew.B_SilkS, "github.com/jad3675/IAW-16M-Box", 62.0, 12.0, 1.2)
    text(board, pcbnew.B_SilkS, "rev D", 62.0, 15.0, 1.2)
    # what every pin is, on the underside behind each header, and the header's name on top
    text(board, pcbnew.B_SilkS, PIN_LABELS["J20"], 48.0, 40.6, 0.9)
    for k, t in enumerate(PIN_LABELS["J21"]):
        text(board, pcbnew.B_SilkS, t, 48.0, 42.6 + 1.9 * k, 0.9)
    text(board, pcbnew.F_SilkS, "BIKE", BIKE_X, W - 17.4, 1.2)
    text(board, pcbnew.F_SilkS, "ACC", ACC_X, W - 17.4, 1.2)
    text(board, pcbnew.F_SilkS, "cut: not at a CAN end", 51.5, 69.3, 0.6)
    text(board, pcbnew.F_SilkS, "cut to free L", 76.3, 19.6, 0.7)
    text(board, pcbnew.F_SilkS, "cut to free K", 76.3, 29.6, 0.7)
    text(board, pcbnew.F_SilkS, "bridge if no return", 72.5, 4.4, 0.7)
    text(board, pcbnew.F_SilkS, "BOOT", 27.0, 24.9, 0.8)
    text(board, pcbnew.F_SilkS, "RESET", 27.0, 18.0, 0.8)
    text(board, pcbnew.F_SilkS, "GPS", 49.8, 48.9, 0.8)
    text(board, pcbnew.F_SilkS, "cut: no USB power", 30.0, 48.9, 0.7)
    text(board, pcbnew.F_SilkS, "USB", 4.0, 35.8, 0.8)
    for ref in sorted(BOTTOM):
        x, y, _ = PLACE[ref]
        text(board, pcbnew.B_SilkS, PARTS[ref][1], x, y + 1.9, 0.7)
    text(board, pcbnew.B_SilkS, "serial", 10.5, 26.6, 0.8)
    board.Save(path)
    return board


if __name__ == "__main__":
    build(f"{HERE}/box.kicad_pcb")
    print("saved")
