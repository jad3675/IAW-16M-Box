"""Writes box.pretty: the two sealed headers, which KiCad's library does not have.

XKB K776280WR-08 and K776280WR-14, right-angle board headers that copy TE's AMPSEAL
776280 and 776267. Every number is from XKB's drawings X-K776280WR-08-PTSNB and
X-K776280WR-14-PTSNB, revision A1 of 2025-01-09 (PCB LAYOUT view and the section):

  holes        1.75 mm, on a 4 mm pitch in three rows 4 mm apart; the middle row is
               shifted 2 mm sideways
  rows         5.80, 9.80 and 13.80 mm in from the board edge
  locating pegs  two 2.80 mm holes, 21.40 mm apart (8 way) or 29.40 mm apart (14 way),
               0.50 mm nearer the edge than the middle row
  pin 1        far row, left, seen from above with the plug opening towards you;
               the last pin is near row, right
  body         reaches 15.85 mm in from the edge (18.60 less the 2.75 mm of flange)

The footprint's origin is the middle of the header on the board edge. +y points off the board.
"""
import sys

HERE = sys.path[0]
ROWS = (-13.8, -9.8, -5.8)          # far, middle, near, from the board edge
PEG_Y = -9.3
BODY_IN = 15.85
PAD, DRILL, PEG = 2.6, 1.75, 2.8      # 2.6 mm lands leave 1.4 mm between neighbours for a track

# name: (pins in the far and near rows, peg spacing, body width on the board, flange width,
#        width of the opening, how far the opening stands out past the edge)
HEADERS = {
    "XKB_K776280WR-08": (3, 21.4, 24.4, 40.8, 24.5, 22.05),
    "XKB_K776280WR-14": (5, 29.4, 32.4, 48.8, 32.5, 22.05),
}


def pins(n):
    """(number, x, y) for an n, n-1, n header."""
    out, num = [], 1
    for row, count in zip(ROWS, (n, n - 1, n)):
        x0 = -(count - 1) * 2.0
        for i in range(count):
            out.append((num, x0 + 4.0 * i, row))
            num += 1
    return out


def line(layer, x1, y1, x2, y2, w=0.12):
    return (f'  (fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) '
            f'(stroke (width {w}) (type solid)) (layer "{layer}"))')


def rect(layer, x1, y1, x2, y2, w=0.12):
    return "\n".join(line(layer, *p, w) for p in
                     ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)))


def text(layer, s, x, y, size=0.8):
    return (f'  (fp_text user "{s}" (at {x:.3f} {y:.3f}) (layer "{layer}") '
            f'(effects (font (size {size} {size}) (thickness {size * 0.15:.3f}))))')


def footprint(name):
    n, pegs, body, flange, shroud, out = HEADERS[name]
    ps = pins(n)
    last = ps[-1][0]
    hb = body / 2
    s = [f'(footprint "{name}" (version 20240108) (generator "box_pcb") (layer "F.Cu")',
         f'  (descr "XKB {name[4:]} sealed right-angle header, {last} way, 4 mm pitch, AMPSEAL pattern")',
         '  (attr through_hole)',
         f'  (fp_text reference "REF**" (at 0 {-BODY_IN - 1.4:.2f}) (layer "F.SilkS") '
         '(effects (font (size 0.8 0.8) (thickness 0.12))))',
         f'  (fp_text value "{name}" (at 0 -2.5) (layer "F.Fab") '
         '(effects (font (size 0.8 0.8) (thickness 0.12))))']
    # the body on the board, and on the drawing layer what hangs off the edge
    s.append(rect("F.Fab", -hb, -BODY_IN, hb, 0, 0.1))
    s.append(rect("F.CrtYd", -hb - 0.5, -BODY_IN - 0.5, hb + 0.5, 0, 0.05))
    s.append(rect("Dwgs.User", -flange / 2, 0, flange / 2, 2.75, 0.1))
    s.append(rect("Dwgs.User", -shroud / 2, 2.75, shroud / 2, out, 0.1))
    # silkscreen: the back of the body and its two sides, clear of the pads
    s.append(line("F.SilkS", -hb, -BODY_IN - 0.15, hb, -BODY_IN - 0.15))
    s.append(line("F.SilkS", -hb - 0.15, -BODY_IN - 0.15, -hb - 0.15, -1.0))
    s.append(line("F.SilkS", hb + 0.15, -BODY_IN - 0.15, hb + 0.15, -1.0))
    for num, x, y in ps:
        if num in (1, n, last - n + 1, last):
            dx = -2.3 if x < 0 else 2.3
            s.append(text("F.SilkS", str(num), x + dx, y, 0.8))
    for num, x, y in ps:
        shape = "roundrect" if num == 1 else "circle"
        extra = " (roundrect_rratio 0.2)" if num == 1 else ""
        s.append(f'  (pad "{num}" thru_hole {shape} (at {x:.3f} {y:.3f}) (size {PAD} {PAD}) '
                 f'(drill {DRILL}) (layers "*.Cu" "*.Mask"){extra})')
    for x in (-pegs / 2, pegs / 2):
        s.append(f'  (pad "" np_thru_hole circle (at {x:.3f} {PEG_Y:.3f}) (size {PEG} {PEG}) '
                 f'(drill {PEG}) (layers "*.Cu" "*.Mask"))')
    s.append(')')
    return "\n".join(s) + "\n"


if __name__ == "__main__":
    import os
    os.makedirs(f"{HERE}/box.pretty", exist_ok=True)
    for name in HEADERS:
        open(f"{HERE}/box.pretty/{name}.kicad_mod", "w").write(footprint(name))
    print(len(HEADERS), "footprints")
