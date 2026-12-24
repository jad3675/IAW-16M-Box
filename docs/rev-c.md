# Rev C: the plan

**Now drawn.** The KiCad project and JLCPCB order files are in [../pcb-c](../pcb-c/README.md),
which also lists where the drawn board differs from this plan (it is 94 x 50 mm, not 85 x 45, and
keeps rev B's regulator) and what has and has not been checked. It has not been ordered or built,
and rev B has not finished its own testing. What follows is the plan as it was written before the
board was drawn.

![Floor plan](rev-c-plan.png)

The floor plan is to scale. Its blocks are areas to aim for, not a layout. `make_rev_c_plan.py`
writes it as an SVG; the picture here is that, rendered.

## What changes, and why

| | Rev B | Rev C |
|---|---|---|
| Size | 110 x 50 mm, drawn to slide into a stock aluminium tube | About 85 x 45 mm, drawn for the printed case |
| Memory | 4 MB module | The 16 MB version of the same module (ESP32-WROOM-32E-N16). Same footprint. |
| Ride log | None on the box; the phone keeps it | A rolling log on the box: about ten hours, packed |
| GPS | None; the phone's | A receiver on the board, with its antenna on a lead |
| Motion | None; the phone's | A six-axis chip on the board |
| Programming | A six-pin header and a USB-serial adapter | USB-C |
| Regulator | A through-hole module, 10 mm tall | A small surface-mount one |
| Terminals | Twelve, with two spare grounds | Eleven: the same blocks, one ground for the ECU plug |
| Grounds | One net. "Leave J1's ground empty" on the bike. | Power ground is the board's ground. The ECU plug's and the AiM's grounds join it through resettable fuses. Connect them all. |
| Input protection | TVS and a reverse diode; the fuse is at the tap | The same, with a resettable fuse on the board as well |
| Supply voltage | Read from the ECU only | Also measured by the box itself, so it is known when the ECU is silent |
| Card slot | None | A footprint, left empty |
| Mounting | Held by its edges | Two holes as well |

What does **not** change: the processor family, the K and L drivers and their pull-ups, both
wideband inputs and their dividers, the AiM output, the solder jumpers on K, L and the wideband
returns, the BOOT and RESET buttons, the LED, and the terminal blocks themselves. The firmware's
ECU side is untouched.

## Terminals

Eleven, at 3.5 mm, in this order from the top. The order follows rev B's, so the case's cable comb
keeps its layout with one more wire in the last notch.

| | Terminal | Lead |
|---|---|---|
| 1 | WB1- | Wideband 1 return |
| 2 | WB1 | Wideband 1 output |
| 3 | WB2- | Wideband 2 return |
| 4 | WB2 | Wideband 2 output |
| 5 | ECU GND | Bike plug position 2. To board ground through a resettable fuse. |
| 6 | L | Bike plug position 1 |
| 7 | K | Bike plug position 3 |
| 8 | AiM GND | To board ground through a resettable fuse |
| 9 | AiM | RS-232 to the AiM dash |
| 10 | GND | Power ground. The board's ground. |
| 11 | +12V | Switched, fused at the tap |

## Grounds and fuses

```
+12V --[resettable fuse]--+--[reverse diode]-- 12 V rail
                          |
                        [TVS]
                          |
GND ----------------------+------------------- board ground
ECU GND --[resettable fuse]------------------- board ground
AiM GND --[resettable fuse]------------------- board ground
```

- The box's supply current returns through GND. Almost nothing flows in the other two: they are
  there so the box agrees with the ECU and the AiM dash about what zero volts is.
- If the power ground comes off, or a main ground on the bike fails, current that tries to cross
  the board through the other two grounds opens their fuses and the board survives.
- The fuse on +12V protects the board. It does not replace the fuse at the tap, which protects the
  wire.
- Resettable fuses are slow and trip earlier when hot. They are sized with margin: the 12 V one to
  hold at least 0.5 A, the ground ones about half that.

## GPS

- A receiver module on the board, about 10 mm square, talking I2C. All three of the processor's
  serial ports are in use (programming, the ECU, AiM), which is why it is I2C.
- A u.FL socket beside it, and a small active antenna on a coax lead, placed under the tail cowl
  facing up. Coax is shielded, so coil noise on the lead does not matter.
- On its own I2C bus, with the motion chip, so that nothing it does can cost a wideband reading.
- A small backup supply for the receiver, so it finds itself again quickly after the key has been
  off.
- First choice u-blox MAX-M10S, second Quectel LC76G. Decided at layout by stock and price.

## Motion

- A six-axis chip (three gyros, three accelerometers) on the second I2C bus, placed near the
  middle of the board.
- First choice LSM6DS3TR-C, second QMI8658C.
- Acceleration comes straight off it. Lean does not: a leaned bike in a steady corner reads
  "upright" to an accelerometer. Lean is worked out from GPS speed and turn rate, with the roll
  gyro filling in between GPS samples.
- It only means anything if the box is fixed rigidly to the bike in a known position. The case
  needs a hard mount for this, not foam.

## Storage

- The 16 MB module, with about 12 MB set aside for a rolling log of rides: every sample the box
  already takes, plus position, speed and motion.
- Downloaded over wifi from a "Rides on the box" list on the box's page, and from the app.
- **These logs hold where the bike has been.** They stay on the box until its owner fetches them,
  behind the box's wifi password, and never go in a repo.
- The card slot footprint is for anyone who wants days of plain files. It is not fitted.

## Processor pins

| Pin | Rev B | Rev C |
|---|---|---|
| 0 | BOOT button | The same |
| 16, 17 | K line receive, transmit | The same |
| 21, 22 | I2C: the wideband ADC | The same, with 4.7 kΩ pull-ups in place of 10 kΩ |
| 25 | AiM transmit | The same |
| 27 | LED | The same |
| 1, 3 | Programming header | USB bridge |
| 32, 33 | | Second I2C: GPS and motion |
| 34 | | Motion chip interrupt |
| 35 | | GPS time pulse |
| 26 | | GPS reset |
| 36 | | Supply voltage, through a divider |
| 18, 19, 23, 5 | | Card slot, if fitted |

Pins 34, 35 and 36 are inputs only, which is all those jobs need. Pin 5 is read at start-up; a card
slot's select line with a pull-up is the level it wants.

## Parts to choose at layout

Each of these is a kind of part, with candidates. None has been checked for stock.

| Job | Kind | Candidates |
|---|---|---|
| 3.3 V | Surface-mount buck regulator rated 36 V or more at the input, as the present module is | To be picked from what is stocked |
| USB | USB-C socket, USB-serial bridge with the usual two-transistor reset circuit | CH340C |
| Bulk capacitor | Lower than the present 10.5 mm | 6.3 mm electrolytic or polymer |
| Resettable fuses | 0.5 A hold at 30 V or more; 0.25 A hold | |
| GPS antenna | Active ceramic patch, about 25 mm, on a u.FL lead | |

## Board

- Four layers. A solid ground layer under the GPS receiver and the wideband dividers is worth more
  than the small extra cost.
- Parts on one side, so it is assembled in one pass. The empty card slot can go underneath.
- The module's antenna at one short end, hanging over an area with no copper. The terminals at the
  other. The regulator next to the terminals, as far from the GPS receiver and the wideband parts
  as the board allows.
- Two 3.2 mm mounting holes, diagonal.
- Test points as bare pads.

## Firmware that rev C needs

None of this is written.

- A partition layout for 16 MB: two firmware slots and the log.
- The GPS receiver and the motion chip, on the second bus.
- The log: writing it, rolling it over, listing and sending rides.
- Speed, position and lean added to what the box sends, so the app, the page and the dash display
  get them. New frame types on the link and new columns on `/events`, with old listeners
  unaffected.
- The box's own supply voltage.
- The Windows tool's bench test, with checks for the new parts.

The same firmware has to keep running on rev B, with the new parts simply absent.

## The case

A new one, smaller: about 105 x 52 x 20 mm against 132 x 55 x 21.5. Different from rev B's in the
power notch (two wires), an opening and plug for USB-C in place of the header, a way out for the
antenna lead, screw bosses for the two holes, and a hard mounting face.

## Before any of this is drawn

1. Rev B finishes its own tests: firmware 0.8 and the tool on the bench, tests and fault clearing
   through the box, Bluetooth from the app, a wideband, the AiM output.
2. The box has been ridden with for long enough to know what is wrong with it.
3. The dash display has shown whether the wifi link holds on the bike, since the same radio and
   the same spot under the tail are in rev C.

## Not decided

- Whether lean is worth the trouble of a rigid, calibrated mount.
- Whether the log should start by itself with the engine or be switched.
- How much of this the dash display should show.
