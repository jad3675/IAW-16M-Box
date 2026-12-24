"""Writes box.kicad_sym: the symbols KiCad's own library does not have."""

def sym(name, ref, footprint, left, right, value=None, width=12.7, ptype=None):
    ptype = ptype or {}
    rows = max(len(left), len(right))
    h = rows * 2.54 + 2.54
    top, bot = h / 2, -h / 2
    out = [f'  (symbol "{name}" (in_bom yes) (on_board yes)',
           f'    (property "Reference" "{ref}" (at 0 {top + 1.27:.2f} 0) (effects (font (size 1.27 1.27))))',
           f'    (property "Value" "{value or name}" (at 0 {bot - 1.27:.2f} 0) (effects (font (size 1.27 1.27))))',
           f'    (property "Footprint" "{footprint}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
           f'    (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
           f'    (symbol "{name}_0_1" (rectangle (start {-width/2:.2f} {top:.2f}) (end {width/2:.2f} {bot:.2f})'
           f' (stroke (width 0.254) (type default)) (fill (type background))))',
           f'    (symbol "{name}_1_1"']
    for side, pins in (("L", left), ("R", right)):
        for i, (num, pname) in enumerate(pins):
            y = top - 2.54 - i * 2.54
            x, ang = (-width/2 - 2.54, 0) if side == "L" else (width/2 + 2.54, 180)
            t = ptype.get(num, "passive")
            out.append(f'      (pin {t} line (at {x:.2f} {y:.2f} {ang}) (length 2.54)'
                       f' (name "{pname}" (effects (font (size 1.27 1.27))))'
                       f' (number "{num}" (effects (font (size 1.27 1.27)))))')
    out.append('    )\n  )')
    return "\n".join(out)

SYMS = [
    sym("L9637D", "U", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("4", "TX"), ("1", "RX"), ("8", "LI"), ("2", "LO")], [("7", "VS"), ("6", "K"), ("3", "VCC"), ("5", "GND")],
        ptype={"4": "input", "1": "output", "8": "input", "2": "output", "7": "power_in", "6": "bidirectional",
               "3": "power_in", "5": "power_in"}),
    # CH340C run from 3.3 V: VCC and V3 are both fed from the rail, so V3 is a supply input here.
    sym("CH340C_3V3", "U", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        [("16", "VCC"), ("4", "V3"), ("5", "UD+"), ("6", "UD-"), ("1", "GND"), ("7", "NC"), ("8", "NC"), ("15", "R232")],
        [("2", "TXD"), ("3", "RXD"), ("13", "~{DTR}"), ("14", "~{RTS}"), ("9", "~{CTS}"), ("10", "~{DSR}"), ("11", "~{RI}"), ("12", "~{DCD}")],
        value="CH340C", width=17.78,
        ptype={"16": "power_in", "4": "power_in", "1": "power_in", "5": "bidirectional", "6": "bidirectional",
               "2": "output", "3": "input", "13": "output", "14": "output", "9": "input", "10": "input",
               "11": "input", "12": "input", "7": "no_connect", "8": "no_connect", "15": "input"}),
    # Quectel LC76G on the L76 footprint: the 18 edge pads. Pins 5, 7, 13, 15, 18 are left open.
    sym("LC76G", "U", "RF_GPS:Quectel_L76",
        [("8", "VCC"), ("6", "V_BCKP"), ("9", "RESET_N"), ("3", "RXD"), ("2", "TXD"), ("16", "I2C_SDA"), ("17", "I2C_SCL"),
         ("5", "RESERVED"), ("7", "RESERVED")],
        [("11", "RF_IN"), ("14", "VDD_RF"), ("13", "ANT_ON"), ("4", "1PPS"), ("1", "GND"), ("10", "GND"), ("12", "GND"),
         ("15", "RESERVED"), ("18", "RESERVED")],
        width=20.32,
        ptype={"8": "power_in", "6": "power_in", "9": "input", "3": "input", "2": "output", "16": "bidirectional",
               "17": "input", "11": "input", "14": "power_out", "13": "output", "4": "output",
               "1": "power_in", "10": "power_in", "12": "power_in",
               "5": "no_connect", "7": "no_connect", "15": "no_connect", "18": "no_connect"}),
]

def write(path):
    with open(path, "w") as f:
        f.write('(kicad_symbol_lib (version 20220914) (generator box_pcb)\n' + "\n".join(SYMS) + '\n)\n')

if __name__ == "__main__":
    write("box.kicad_sym")
