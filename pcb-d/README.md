# Daughter box PCB, rev D

**Ordered on 2026-12-27. Not here yet, so not built or tried.** Rev B ([../pcb](../pcb/README.md)) is the board that exists and
works. Rev C ([../pcb-c](../pcb-c/README.md)) was drawn and never built; rev D is rev C's circuit
with the screw terminals replaced by two sealed plugs and three things added: CAN, a 5 V supply,
and spare inputs. A KiCad 9 project with JLCPCB order files: a 96 x 70 mm four-layer board, parts
on the top only.

![top](fab/render-top.png)

## What changed from rev C

| | Rev C | Rev D |
|---|---|---|
| Wires | Eleven screw terminals on the short end | Two sealed right-angle headers side by side on the long edge: an 8-way for the bike, a 14-way for everything else |
| Board | 94 x 50 mm | 96 x 70 mm. The two header flanges are 89.6 mm wide together. |
| CAN | none | TJA1051T/3 transceiver on pins 13 (TX), 14 (RX) and 15 (listen-only), brought out on both plugs |
| 5 V | none | K7805-1000R3 from the 12 V rail: feeds the CAN transceiver, and sensors through a resettable fuse |
| Spare inputs | none | A second ADS1115 (address 49h): two 0-5 V inputs, one thermistor input, and a reading of the 5 V output |
| Button | none | One input to pin 2, for a button to ground |
| USB-C | Bottom edge | Left edge, so the long edge is free for the headers |
| Mounting holes | Diagonal corners | Top right and bottom left |

Everything else is rev C's, part for part and on the same processor pins: the K and L drivers,
both wideband inputs, the AiM output, GPS, motion chip, card slot, USB bridge, fuses, supply
reading. From 0.11 one firmware runs on both boards and uses what a rev D has:
[../docs/rev-d-firmware.md](../docs/rev-d-firmware.md). **That has not been tried on a board.**

## The two plugs

XKB K776280WR-08 and K776280WR-14: copies of TE's AMPSEAL 776280 and 776267 headers, which JLC
stocks. Pin 1 is the far row's left pin, looking into the header from outside the box. The pin
tables are printed on the underside of the board.

**J20, bike, 8-way.** The only harness that changes from one bike to another.

| Pin | | Notes |
|---|---|---|
| 1 | +12 V | switched, fused at the tap. Through a 0.5 A resettable fuse on the board. |
| 2 | Ground | power ground: the board's ground |
| 3 | K | 916: diagnostic plug pin 3 (white) |
| 4 | L | 916: diagnostic plug pin 1 (blue) |
| 5 | ECU ground | 916: diagnostic plug pin 2 (white/red). Board ground through a fuse. |
| 6 | CAN H | the same bus as on the other plug |
| 7 | CAN L | |
| 8 | spare | goes to a bare pad on the underside marked SPARE, and nowhere else |

**J21, accessories, 14-way.** The same on every bike.

| Pin | | Notes |
|---|---|---|
| 1 | WB1 | wideband 1 signal, 0-5 V |
| 2 | WB1- | wideband 1 return |
| 3 | WB2 | wideband 2 signal |
| 4 | WB2- | wideband 2 return |
| 5 | Ground | for the sensors on pins 6 to 9 and the button |
| 6 | +5 V out | for sensors. Through a 0.5 A resettable fuse. |
| 7 | AIN1 | 0-5 V. Loads the sensor with 20 k. |
| 8 | AIN2 | 0-5 V. Loads the sensor with 20 k. |
| 9 | TEMP | thermistor to ground; 4.7 k pull-up to 3.3 V on the board |
| 10 | AiM | RS-232 out |
| 11 | AiM ground | board ground through a fuse |
| 12 | CAN H | |
| 13 | CAN L | |
| 14 | Button | a switch to pin 5. Pressed reads low. |

The wideband controller's own 12 V does **not** come through the box: the board's input fuse
holds 0.5 A and a sensor heater draws more than that.

**Which headers, and what mates with them.** The parts list has the white ones, because JLC had
100 and 15 of those on 2026-12-26 against 3 and 6 of the black. White and black are keyed
differently, so the plug on the harness has to be the same colour as the header. The footprint is
the same for every colour.

| | Header on the board | Plug for the harness | |
|---|---|---|---|
| 8-way, white | K776280WR-08-PTSNW, C5138057 | K776280H-08-PTW, C5147619 | on the parts list |
| 14-way, white | K776280WR-14-PTSNW, C5138059 | K776280H-14-PTW, C5138060 | on the parts list |
| 8-way, black | K776280WR-08-PTSNB, C2997453 | K776280H-08-PTB, C2997459 | to use these, change the two numbers in `design.py` |
| 14-way, black | K776280WR-14-PTSNB, C2997458 | K776280H-14-PTB, C2997463 | |
| Crimp terminal | | K776280T-PSN, C2997465 | 22 per box |

JLC only sells parts as part of an assembled board. The plugs and terminals come from LCSC,
which is the same catalogue and ships loose parts.

## What is new, and how it is wired

| | Part | How it is wired |
|---|---|---|
| CAN | TJA1051T/3 | 5 V supply, 3.3 V logic. TXD from pin 13. RXD to pin 14 through 1 k. Its listen-only pin (S) is pulled up to 3.3 V and goes to pin 15: **the box cannot transmit until the firmware pulls pin 15 low.** 120 ohm termination through JP6, which is bridged. |
| 5 V | K7805-1000R3 | From the 12 V rail after the reverse diode. Needs 8 V at its input, so the 5 V rail will sag while the engine is cranking. |
| Second ADC | ADS1115, address 49h | On the first I2C bus with the wideband ADC (48h). Channel 0: AIN1 halved. Channel 1: AIN2 halved. Channel 2: the thermistor node, through 10 k. Channel 3: the 5 V output halved, so a sensor that follows its supply can be corrected. |
| Button | 4.7 k and 100 nF | To pin 2. There is no pull-up on the board, on purpose: pin 2 has to be low or open for the module to accept a download. The firmware turns on the pin's own pull-up. |

Every input that leaves the box reaches its chip through at least 4.7 k, so a wire shorted to
battery voltage puts a milliamp or two into a protection diode and no more.

**One CAN bus, on both plugs.** The processor has one CAN controller. On a 916 the bus is whatever
is on the accessory plug (a wideband controller with CAN, say). On a bike with CAN diagnostics it
would be the bike, through the bike plug. Both at once only works if they run at the same speed.

## On the bench

- **JP3, JP4** bridged: cut to take the K or L driver off the bike. **JP1, JP2** open: bridge
  when a wideband controller has no separate signal return. As rev B.
- **JP5** bridged: joins the USB regulator's output to the 3.3 V rail. As rev C.
- **JP6** bridged: the 120 ohm CAN termination. Cut it if the box is not at an end of the bus.
- **Underside pads.** Serial: TXD0, RXD0, EN, IO0, 3V3, GND. Test: K, L, TX, RX, 12V, the GPS
  receiver's serial input, and SPARE (bike plug pin 8).
- With USB only, there is no 5 V rail: the CAN transceiver is off and the spare inputs read
  nothing useful. Everything else works as on rev C.

## Layers

Top: parts and most tracks. Layer 2: ground, one unbroken plane, no tracks. Layer 3: tracks, and
3.3 V poured in the rest. Bottom: tracks, the pads, ground poured in the rest.
Tracks 0.2 mm, clearance 0.15 mm; K and L 0.4 mm with 0.3 mm clearance; supply tracks 0.5 mm.
All inside JLC's ordinary four-layer limits.

## What was checked

- KiCad's electrical rule check on the schematic: no errors.
- Every pad's net on the board compared with the schematic's netlist: 432 pins, no differences.
- KiCad's design rule check on the routed board: no errors, nothing unconnected. The warnings are
  silkscreen overlaps.
- The header footprints against XKB's drawings (X-K776280WR-08-PTSNB and -14-PTSNB, revision A1):
  hole size, pitch, row distances from the board edge, peg holes, pin numbering. `footprints.py`
  lists each number and where on the drawing it comes from.
  The pin numbering was read from the PCB LAYOUT view, taken as seen from the component side, and
  agrees with the view into the mating face: pin 1 is on the left in both. If it were mirrored
  the header would still fit, since the hole pattern is symmetrical, and only the numbers in the
  two pin tables would swap left for right.
- Each new part's LCSC number and stock, in JLC's catalogue through jlcsearch on 2026-12-26.
- The new processor pins against the module's start-up rules: pin 15 is pulled high (allowed),
  pin 2 is left to float or is pulled low by the button (allowed), pin 12 is not used.

## What was not

Everything in rev C's list still applies, because none of rev C has been built either: the GPS
footprint, the card slot's direction, the antenna feed, two regulators on one rail, the input
fuse when hot. See [../pcb-c/README.md](../pcb-c/README.md). New in rev D:

- **The headers are copies, and only their drawing has been seen.** Not one has been held.
  Whether it seals against the plug, and whether the plug latches properly, is unknown. If it
  disappoints, TE's own 776280-1 and 776267-1 should drop into the same holes: the hole pattern
  was drawn from XKB's drawing, and XKB says it copies TE's. That has not been checked against
  TE's drawing.
- **Temperature.** XKB rates these headers to 85 C. TE rates its own to 125 C. Under the seat or
  in the tail, not beside the engine.
- **The seal to the case.** Each header has a flange with four screw holes that goes against a
  panel. XKB's drawing does not show a gasket on it. The case has to make that seal.
- **Stock.** 15 of the white 14-way header were listed. That is enough for a few boards, not for
  a batch.
- **K7805-1000R3's pins.** Taken to be the same as the K7803-1000R3 on rev B (same maker, same
  series, same case): 1 in, 2 ground, 3 out. Its data sheet was not opened.
- **Placement of the headers by JLC.** They are through-hole parts with their bodies hanging off
  the board edge. JLC's models for them have never been seen in the placement preview.
- **The firmware for all of it** (0.11) has only met a desk and an emulator. CAN is listened to,
  not decoded. See [../docs/rev-d-firmware.md](../docs/rev-d-firmware.md).
- **The 5 V rail is a switching regulator's.** Nothing has measured how clean it is. The fourth
  ADC channel is there so readings can be taken as a fraction of it.
- **The layout is a machine's,** as on rev C, apart from the USB socket's tracks and the bike
  plug's four heavy wires, which were laid by hand in `route.py`.
- **The case.** None is drawn. See below for what it has to fit.

## For the case

From XKB's drawings, for each header:

| | 8-way | 14-way |
|---|---|---|
| Flange | 40.8 x 31.9 mm | 48.8 x 31.9 mm |
| Opening in the panel | 24.5 wide, 24.2 to 24.7 high, corners 6.6 to 6.8 radius | 32.0 to 32.5 wide, same height and corners |
| Screw holes, 3.0 to 3.3 mm | 27.4 apart at the top, 30.4 apart at the bottom, 18.1 between the rows | 35.4 apart at the top, 38.4 at the bottom, 18.1 between the rows |
| Stands out past the board edge | 22 mm | 22 mm |
| Reaches in over the board | 15.9 mm | 15.9 mm |

The header centres are 26.6 mm (14-way) and 73.4 mm (8-way) from the board's left edge. The
board's edge is against the back of the flanges. The tallest parts on the board are the two
regulators and the big capacitor, about 10.5 mm. USB-C is on the left edge, 42.5 mm down from
the top. The card goes in at the top edge.

## Ordering from JLCPCB

1. Upload `fab/16M-box-D-gerbers.zip`. It should be read as **4 layers**, 96 x 70 mm.
2. Turn on PCB Assembly: **Standard**, **top side**.
3. Upload `fab/jlc-bom.csv` and `fab/jlc-cpl.csv`.
4. Check every part in the placement preview. The angles are rev C's, so the same list applies:
   - **Seen right on rev B's order:** the module, U1, U3, U4, U5.
   - **Same footprint as a checked part, different part:** U8 (CH340C), U11 (CAN transceiver),
     U13 (second ADC): pin 1 dot at the small triangle on the board.
   - **Seen right in rev C's preview:** Q1, Q2, Q3, U7, J11 (card slot), and J10 (antenna socket)
     after its quarter turn.
   - **Not seen at all, look hard:** **J20 and J21 (the headers)**: bodies hanging off the bottom
     edge, pins in the holes, pin 1 at the square pad. **J7 (USB-C)** has moved to the left edge
     and turned: its mouth must be at the edge.
   - U9 (GPS), U10 (motion chip): pin 1 dot at the triangle.
   - D1, D2, D4: band at the marked end. C1: + on the "+". U2 and U12: the two regulators are
     the same shape, the 3.3 V one above the bike header, the 5 V one between the headers.

   Fix anything wrong in `ROT_FIX` in `make_jlc.py`, run it, upload the placement file again.
5. Choose Review Before Payment, as on rev B.

If JLC cannot fit a header, order the board without it and solder it in by hand: the pins are
1.3 mm in 1.75 mm holes on a 4 mm pitch.

## Building it again

```
python3 build.py /path/to/freerouting.jar
```

needs KiCad 9 (`kicad-cli`, `pcbnew` for Python), `kicad_sch_api`, Java, `xvfb-run` and
Freerouting 2.1.0. It writes the footprints, the schematic, the board, `bom.csv` and everything
in `fab/`. The router does not give the same tracks twice, and on this board it does not always
finish; `build.py` runs it again until the rule check passes, five tries at most.

| File | |
|---|---|
| `design.py` | Every part, its nets and its LCSC number. The one place to change the circuit. |
| `footprints.py` | The two header footprints, from XKB's drawings |
| `symbols.py` | Symbols KiCad's library lacks |
| `make_sch.py` | Schematic |
| `make_pcb.py` | Placement, outline, silkscreen |
| `route.py` | Hand-laid tracks, the autorouter, copper pours |
| `tidy.py` | Removes tracks the router leaves ending in mid-air |
| `make_bom.py`, `make_jlc.py` | Parts list, order files, pictures |
