# Daughter box PCB, rev C

**Drawn, not ordered, not built.** Rev B ([../pcb](../pcb/README.md)) is the board that exists and
works. This folder is rev C as a KiCad 9 project with JLCPCB order files: a 94 x 50 mm
four-layer board, parts on the top only.

![top](fab/render-top.png)

What rev C is for is in [../docs/rev-c.md](../docs/rev-c.md). This file is what was actually
drawn, what was checked, and what was not.

## What is on it

Carried over from rev B part for part, with the same pins on the processor: the K and L drivers and
pull-ups, both wideband inputs with their dividers and ADC, the AiM output, the input protection,
the 3.3 V regulator, the buttons, the LED and the solder jumpers. **The firmware that runs on rev B
uses the same pins, so it should run on this board unchanged. That has not been tried.**

New:

| | Part | How it is wired |
|---|---|---|
| Memory | ESP32-WROOM-32E-N16 | Same footprint as rev B's 4 MB module |
| GPS | Quectel LC76G | Second I2C bus (pins 32, 33). Time pulse to pin 35, reset from pin 26 through a transistor, serial output to pin 39 as a way in if I2C disappoints. u.FL socket for an active antenna, fed 3.3 V. |
| Motion | LSM6DS3TR-C | Second I2C bus, address 6Ah, interrupt to pin 34 |
| USB-C | CH340C bridge with the usual two-transistor automatic reset | Programs the board. USB also powers it through its own small regulator, so it can be flashed on the bench with nothing else connected. |
| Fuses | Three resettable, 0.5 A hold, 30 V | One in the +12 V input, one each between the ECU plug's ground and the AiM's ground and the board's ground |
| Supply reading | 100 k and 10 k divider | The 12 V rail (after the reverse diode) to pin 36. 16 V reads 1.45 V. |
| Card | microSD slot, Molex 104031-0811, fitted | On the top edge beside the module; the card goes in from outside the board and stands 3 mm proud of the edge. SPI: CS 5, SCK 18, MISO 19, MOSI 23. Card switch to pin 4. |
| Mounting | Two 3.2 mm holes | Diagonal corners |

## Wires

Eleven screw terminals along the wire end, 3.5 mm pitch, the same blocks as rev B (one is a
three-way). Top to bottom, as printed beside them:

| Printed | Lead |
|---|---|
| WB1- | wideband 1 return |
| WB1 | wideband 1 signal |
| WB2- | wideband 2 return |
| WB2 | wideband 2 signal |
| E GND | bike plug pin 2 (white/red). Board ground through a fuse. |
| L | bike plug pin 1 (blue) |
| K | bike plug pin 3 (white) |
| A GND | AiM ground. Board ground through a fuse. |
| AiM | AiM RS-232 |
| GND | power ground: the board's ground |
| +12V | switched, fused at the tap |

## On the bench

- **JP3, JP4** bridged: cut to take the K or L driver off the bike. **JP1, JP2** open: bridge
  when a wideband controller has no separate signal return. As rev B.
- **JP5** bridged: joins the USB regulator's output to the 3.3 V rail. Cut it if USB power ever
  has to be taken off the rail.
- **Underside pads.** Serial: TXD0, RXD0, EN, IO0, 3V3, GND, for a USB-serial adapter if the USB
  bridge does not work. The bridge reaches RXD0 through 1 k, so an adapter wins. Test: K, L, TX,
  RX, 12V, and the GPS receiver's serial input.

## Where it differs from the plan

| The plan said | What was drawn | Why |
|---|---|---|
| About 85 x 45 mm | 94 x 50 mm (rev B is 110 x 50) | Everything rev B has, plus the new parts, does not fit in 85 x 45 on one side. |
| A small surface-mount regulator, a lower capacitor | Rev B's through-hole regulator and 10.5 mm capacitor | Both are known to work. So the board is no lower than rev B. |
| A backup supply for the GPS receiver | None: its backup pin is tied to 3.3 V | No part was chosen. The receiver starts cold every time the key goes on, which takes it about half a minute under open sky. |
| A card slot footprint, left empty, underneath | A slot on top, fitted | Asked for. On top so the board is still assembled from one side. |
| Module's antenna at the short end | Module in a corner, antenna along the long edge at the end away from the wires | It wastes less board. The corner under and beside the antenna has no copper on any layer. |
| | A USB regulator | Not in the plan. Lets the board be flashed from USB alone. |

## Layers

Top: parts and most tracks. Layer 2: ground, one unbroken plane, no tracks. Layer 3: tracks, and
3.3 V poured in the rest. Bottom: a few tracks, the pads, ground poured in the rest.
Tracks 0.2 mm, clearance 0.15 mm (0.13 mm between the motion chip's own lands, which is the
library footprint), vias 0.3 mm drill. All inside JLC's ordinary four-layer limits.

## What was checked

- KiCad's electrical rule check on the schematic: no errors. Two warnings, both for the motion
  chip's address and unused-bus pins being tied to ground, which is intended.
- Every pad's net on the board compared with the schematic's netlist: 311 pins, no differences.
- KiCad's design rule check on the routed board: no errors, nothing unconnected. The warnings are
  silkscreen overlaps.
- Each new part's LCSC number was found on LCSC's or JLC's site on 2026-12-24, and each new
  pinout was taken from the maker's document or KiCad's library symbol.

## What was not

Rev B needed one part swapped and several angles fixed at order time. Expect the same here.

- **Stock.** A part page existing is not stock on JLC's assembly line. The ones to watch: the
  LC76G (C7437114, listed "Standard assembly only"), the three-way terminal (C474893: on LCSC,
  not seen in JLC's assembly list; if it is missing, order the board without it and fit one by
  hand), the LSM6DS3TR-C, the 16 MB module.
- **The GPS receiver's footprint.** It sits on KiCad's footprint for the Quectel L76. Quectel
  says the LC76G is footprint-compatible with the L76. The LC76G has ten more pads underneath,
  which this footprint does not have and this board does not use; the top layer under the
  receiver is kept bare of copper so they face nothing but solder mask. Not confirmed against
  Quectel's own land pattern drawing.
- **The card slot's direction.** It is placed by the outline in KiCad's footprint for this part,
  which shows the card entering at the end with the eight contacts. That end is at the board
  edge. Not checked against Molex's drawing. Whether the card switch closes or opens with a
  card in is for the firmware to find out.
- **The GPS antenna feed** (10 ohm, 68 nH, 100 pF) is copied from the schematic of Waveshare's
  ESP32-S3 board that carries the same receiver, not worked out. It suits a 3.3 V active antenna.
- **Two regulators on one rail.** With USB only, the USB regulator holds the 3.3 V rail up and
  the main regulator's output is driven with its input dead; with 12 V only, the other way round.
  Development boards do the second all the time. The first depends on the K7803's insides and is
  not in its data sheet. JP5 is there in case.
- **The resettable fuse in the 12 V input** holds 0.5 A at room temperature and less when hot.
  The board draws well under that, but it has not been measured hot, at cranking voltage, with
  the wifi transmitting.
- **The layout is a machine's.** Parts were placed by hand; the tracks were laid by an autorouter
  and passed the rule check. Nobody has looked at it as a radio or analogue layout. The GPS
  antenna line is about 5 mm long and the wideband parts are arranged as on rev B.
- **Placement angles.** See below.
- **The case.** Rev B's does not fit. None is drawn.
- **Firmware** for the GPS, the motion chip, the card, the log and the supply reading: none is
  written.

## Ordering from JLCPCB

1. Upload `fab/16M-box-C-gerbers.zip`. It should be read as **4 layers**, 94 x 50 mm.
   Leave the layer order as it is read from the file names (F, In1, In2, B) and the other options
   at their defaults.
2. Turn on PCB Assembly: **Standard**, **top side**.
3. Upload `fab/jlc-bom.csv` and `fab/jlc-cpl.csv`.
4. Check every part in the placement preview. `make_jlc.py` turns parts by the angle JLC's
   models are known or believed to need:
   - **Seen right on rev B's order:** the module (antenna to the bare corner), U1, U3, U4, U5.
   - **Same footprint as a checked part, different part:** U8 (CH340C): pin 1 dot at the small
     triangle on the board.
   - **Turned by the usual amount, and seen right in the preview on 2026-12-24:** Q1, Q2, Q3, U7.
   - **Seen wrong in that preview and turned half a turn since:** J11 (card slot). Its eight
     leads must sit on the eight pads at the board edge. Seen right after the turn.
   - **Seen wrong and turned a quarter turn since:** J10 (antenna socket). Its two wide lugs go
     on the two wide pads, its centre lead points at the receiver. Look again.
   - **Not turned at all, and not symmetrical. Look at each:** J7 (USB-C: mouth at the board
     edge), U9 (GPS: pin 1 dot at the triangle), U10 (motion chip: pin 1 dot at the triangle),
     J2 and the other terminals (wire
     entry facing the board's end).
   - D1, D2, D4: band at the marked end. C1: + on the "+".

   Fix anything wrong in `ROT_FIX` in `make_jlc.py`, run it, upload the placement file again.
5. Choose Review Before Payment, as on rev B.

JLC cannot load firmware. First flash is by USB: plug it in, and the bridge should put the
module in download mode by itself. If it does not, hold BOOT, tap RESET, let go of BOOT.

## Building it again

```
python3 build.py /path/to/freerouting.jar
```

needs KiCad 9 (`kicad-cli`, `pcbnew` for Python), `kicad_sch_api`, Java, `xvfb-run` and
Freerouting 1.9. It writes the schematic, the board, `bom.csv` and everything in `fab/`.
The router does not give the same tracks twice, so a rebuild is a different board with the same
connections; `build.py` runs it again until the rule check passes.

| File | |
|---|---|
| `design.py` | Every part, its nets and its LCSC number. The one place to change the circuit. |
| `symbols.py` | Symbols KiCad's library lacks |
| `make_sch.py` | Schematic |
| `make_pcb.py` | Placement, outline, silkscreen |
| `route.py` | Hand-laid tracks, the autorouter, copper pours |
| `make_bom.py`, `make_jlc.py` | Parts list, order files, pictures |
