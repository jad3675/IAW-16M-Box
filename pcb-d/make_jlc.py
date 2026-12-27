"""Writes the JLCPCB order files: Gerbers + drill zip, parts list (BOM) and placement (CPL),
and the schematic PDF and two pictures. Every part with an LCSC number in design.LCSC is
assembled, through-hole included. Test pads, solder jumpers and mounting holes have no part.
Needs kicad-cli."""
import csv, os, shutil, subprocess, sys, zipfile
from design import PARTS, LCSC, NO_PART

HERE = sys.path[0]
FAB = f"{HERE}/fab"
PCB = f"{HERE}/box.kicad_pcb"
# JLC's part models don't share KiCad's zero angle. JLC's rotation is counterclockwise seen
# from the top. CHECKED: seen right in JLC's placement preview on the rev B order.
CHECKED = {"ESP32-WROOM-32E": 270, "SOIC-8_3.9x4.9mm_P1.27mm": 270, "SOIC-16_3.9x9.9mm_P1.27mm": 270,
           "VSSOP-10_3x3mm_P0.5mm": 270}
# GUESSED: the usual correction for these packages, never seen in a preview. The CH340C shares
# the MAX3232's footprint and so its checked angle, but it is a different part model.
GUESSED = {"SOT-23": 180, "SOT-223-3_TabPin2": 180}
# SEEN: wrong in JLC's preview on the rev C order of 2026-12-24 and turned here. The card slot's
# model came in with its eight leads at the end away from the pads (seen right after the turn);
# the antenna socket's came in a quarter turn out, its two wide lugs across the narrow pad.
SEEN = {"microSD_HC_Molex_104031-0811": 180, "U.FL_Hirose_U.FL-R-SMT-1_Vertical": 90}
# Not corrected at all, and not symmetrical: look at each of these in the preview.
LOOK = ("USB_C_Receptacle_HRO_TYPE-C-31-M-12", "Quectel_L76", "LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y",
        "XKB_K776280WR-08", "XKB_K776280WR-14")
ROT_FIX = CHECKED | GUESSED | SEEN


LCSC_NAME = {"C2997453": "8-way sealed header K776280WR-08-PTSNB", "C2997458": "14-way sealed header K776280WR-14-PTSNB",
             "C318884": "Tact switch", "C585350": "microSD slot"}


def run(*args):
    subprocess.run(["kicad-cli", *args], check=True, capture_output=True)


def gerbers():
    tmp = "/tmp/box-gerbers"
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    run("pcb", "export", "gerbers", "-l", "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,F.Paste,Edge.Cuts",
        "--subtract-soldermask", "-o", tmp + "/", PCB)
    run("pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th", "-u", "mm", "-o", tmp + "/", PCB)
    with zipfile.ZipFile(f"{FAB}/16M-box-D-gerbers.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(tmp)):
            z.write(f"{tmp}/{f}", f)


def bom_cpl():
    run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "front", "-o", "/tmp/box-pos.csv", PCB)
    pos = {r["Ref"]: r for r in csv.DictReader(open("/tmp/box-pos.csv"))}
    groups, missing = {}, []
    with open(f"{FAB}/jlc-cpl.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for ref, (lib, val, fp, pins, note) in PARTS.items():
            part = LCSC.get((val, fp))
            if not part:
                if ref not in NO_PART:
                    missing.append(ref)
                continue
            r = pos[ref]
            pkg = fp.split(":")[1]
            y = float(r["PosY"])
            if pkg.startswith("XKB_"):
                # the header footprints' origin is on the board edge; give JLC the middle of
                # the pin field instead (both headers sit unrotated on the bottom edge)
                y += 9.8
            w.writerow([ref, r["PosX"] + "mm", f"{y:.6f}mm", "Top",
                        (float(r["Rot"]) + ROT_FIX.get(pkg, 0)) % 360])
            groups.setdefault((pkg, part[0]), []).append((ref, val))
    with open(f"{FAB}/jlc-bom.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (pkg, lcsc), items in groups.items():
            vals = sorted({v for _, v in items})
            w.writerow([LCSC_NAME.get(lcsc, " / ".join(vals)), ",".join(r for r, _ in items), pkg, lcsc])
    if missing:
        sys.exit(f"no LCSC part for {missing}")
    return sum(len(v) for v in groups.values()), len(groups)


def pictures():
    run("sch", "export", "pdf", "-o", f"{FAB}/16M-box-D-schematic.pdf", f"{HERE}/box.kicad_sch")
    for side in ("top", "bottom"):
        run("pcb", "render", "--side", side, "-w", "1880", "-h", "1400", "--zoom", "0.9", "-o", f"{FAB}/render-{side}.png", PCB)


if __name__ == "__main__":
    os.makedirs(FAB, exist_ok=True)
    gerbers()
    pictures()
    print("%d parts, %d lines" % bom_cpl())
