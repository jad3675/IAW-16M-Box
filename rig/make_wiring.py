"""Draws wiring.svg: the rig's breadboard, from the box's terminals on the left to the ESP32's pins
on the right. python make_wiring.py"""
from pathlib import Path

W, H = 1040, 800
LEFT, RIGHT = 190, 850          # where the wires leave the box's terminals and reach the ESP32's pins
out = []


def line(*pts, color="#222", width=2):
    out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linejoin="round"/>' %
               (" ".join("%g,%g" % p for p in pts), color, width))


def text(x, y, s, size=14, anchor="start", weight="normal", color="#222"):
    out.append('<text x="%g" y="%g" font-size="%d" text-anchor="%s" font-weight="%s" fill="%s">%s</text>' % (x, y, size, anchor, weight, color, s))


def dot(x, y):
    out.append('<circle cx="%g" cy="%g" r="4" fill="#222"/>' % (x, y))


def resistor(x, y, label, value, vertical=False):
    """Centred on (x, y). Returns its two ends."""
    if vertical:
        out.append('<rect x="%g" y="%g" width="16" height="44" fill="#fff" stroke="#222" stroke-width="2"/>' % (x - 8, y - 22))
        text(x + 14, y - 2, label, 12, weight="bold")
        text(x + 14, y + 13, value, 12)
        return (x, y - 22), (x, y + 22)
    out.append('<rect x="%g" y="%g" width="44" height="16" fill="#fff" stroke="#222" stroke-width="2"/>' % (x - 22, y - 8))
    text(x, y - 13, "%s  %s" % (label, value), 12, "middle")
    return (x - 22, y), (x + 22, y)


def ground(x, y):
    line((x, y), (x, y + 10))
    for i, half in enumerate((12, 8, 4)):
        line((x - half, y + 10 + i * 5), (x + half, y + 10 + i * 5))


def terminal(y, name, sub, color):
    out.append('<rect x="40" y="%g" width="150" height="30" fill="%s" stroke="#222" stroke-width="1.5"/>' % (y - 15, color))
    text(50, y + 5, name, 14, weight="bold")
    text(182, y + 5, sub, 12, "end")


def pin(y, name, sub=""):
    out.append('<rect x="%g" y="%g" width="150" height="30" fill="#e8eef7" stroke="#222" stroke-width="1.5"/>' % (RIGHT, y - 15))
    text(RIGHT + 10, y + 5, name, 14, weight="bold")
    text(RIGHT + 142, y + 5, sub, 12, "end")


text(40, 34, "Box, rev B: screw terminals", 16, weight="bold")
text(RIGHT + 150, 34, "ESP32 dev board", 16, "end", "bold")
text(W / 2, 34, "Breadboard", 16, "middle", "bold", "#666")

# ---- K
ky = 110
terminal(ky, "K", "J8 lower", "#fde9c8")
pin(ky, "GPIO16", "K in")
pin(ky + 110, "GPIO17", "K out")
a, b = resistor(520, ky, "R3", "33 k")
line((LEFT, ky), a)
line(b, (RIGHT, ky))
dot(300, ky)
dot(700, ky)
p, q = resistor(700, ky + 50, "R4", "10 k", True)
line((700, ky), p)
ground(700, q[1])
# the transistor: collector up to K, emitter to ground, base to GPIO17 through R1
tx, ty = 300, ky + 110
out.append('<circle cx="%g" cy="%g" r="24" fill="#fff" stroke="#222" stroke-width="2"/>' % (tx, ty))
out.append('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="#222" stroke-width="3"/>' % (tx + 8, ty - 14, tx + 8, ty + 14))
line((tx + 8, ty - 6), (tx - 6, ty - 18), (tx - 6, ty - 24))        # collector
line((tx + 8, ty + 6), (tx - 6, ty + 18), (tx - 6, ty + 24))        # emitter
out.append('<polygon points="%g,%g %g,%g %g,%g" fill="#222"/>' % (tx - 6, ty + 18, tx + 3, ty + 15, tx - 2, ty + 8))
line((tx - 6, ty - 24), (tx - 6, ky + 30), (300, ky + 30), (300, ky))
ground(tx - 6, ty + 24)
text(tx - 36, ty - 30, "Q1", 12, "end", "bold")
text(tx - 36, ty - 15, "NPN", 12, "end")
text(tx - 14, ty - 28, "C", 11, "end", color="#666")
text(tx - 22, ty + 40, "E", 11, "end", color="#666")
text(tx + 30, ty - 8, "B", 11, color="#666")
a, b = resistor(520, ty, "R1", "1 k")
line((tx + 8, ty), a)
line(b, (RIGHT, ty))
dot(400, ty)
p, q = resistor(400, ty + 50, "R2", "10 k", True)
line((400, ty), p)
ground(400, q[1])

# ---- L
ly = 340
terminal(ly, "L", "J2 lower", "#fde9c8")
pin(ly, "GPIO4", "L in")
a, b = resistor(520, ly, "R5", "33 k")
line((LEFT, ly), a)
line(b, (RIGHT, ly))
dot(700, ly)
p, q = resistor(700, ly + 50, "R6", "10 k", True)
line((700, ly), p)
ground(700, q[1])

# ---- AiM
ay = 470
terminal(ay, "AiM", "J4 lower", "#dcefd9")
pin(ay, "GPIO27", "AiM in")
a, b = resistor(520, ay, "R7", "33 k")
line((LEFT, ay), a)
line(b, (RIGHT, ay))
dot(650, ay)
dot(750, ay)
p, q = resistor(650, ay + 50, "R8", "47 k", True)
line((650, ay), p)
ground(650, q[1])
# the diode: cathode (bar) up at the signal, anode to ground
dx, dy = 750, ay + 50
line((dx, ay), (dx, dy - 10))
out.append('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="#222" stroke-width="3"/>' % (dx - 10, dy - 10, dx + 10, dy - 10))
out.append('<polygon points="%g,%g %g,%g %g,%g" fill="#222"/>' % (dx, dy - 10, dx - 10, dy + 8, dx + 10, dy + 8))
line((dx, dy + 8), (dx, dy + 22))
ground(dx, dy + 22)
text(dx + 16, dy - 2, "D1", 12, weight="bold")
text(dx + 16, dy + 13, "1N4148", 12)
text(dx + 16, dy + 28, "band up", 11, color="#666")

# ---- wideband
for i, (y, gpio, j) in enumerate(((600, "GPIO25", "J3"), (680, "GPIO26", "J9")), 1):
    terminal(y, "Wideband %d" % i, j + " lower", "#d9e8f7")
    terminal(y + 34, "WB %d return" % i, j + " upper", "#d9e8f7")
    pin(y, gpio, "DAC %d" % i)
    line((LEFT, y), (RIGHT, y))
    line((LEFT, y + 34), (260, y + 34))
    ground(260, y + 34)

# ---- ground and power
gy = 765
terminal(gy, "Ground", "J8 upper", "#eee")
pin(gy, "GND")
line((LEFT, gy), (RIGHT, gy), width=3)
text(W / 2, gy - 8, "one wire joins the two grounds; every ground symbol above goes to it", 12, "middle", color="#666")
text(40, 66, "+12 V and ground (J1) come from a bench supply, not from the rig.", 12, color="#666")
text(40, 82, "The ESP32 is powered by its USB cable.", 12, color="#666")

svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="Helvetica, Arial, sans-serif">'
       '<rect width="100%%" height="100%%" fill="#fff"/>%s</svg>\n' % (W, H, W, H, "".join(out)))
Path(__file__).with_name("wiring.svg").write_text(svg, encoding="utf-8")
print("wiring.svg written")
