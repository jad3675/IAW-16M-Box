# Firmware on a rev D board

From 0.11 one firmware image runs on both boards. This page is what it does on a rev D beyond
what it does on a rev B, how each part is tested, and what has never met hardware.

**None of this has run on a rev D board: none exists yet.** The sums and formats are tested on a
desk; the flash code has run on an emulated ESP32; the parts that talk to chips have only been
compiled. The bench test (below) is how a real board gets checked part by part when one arrives.

## Which board it is

At start-up the firmware asks address 49h on the first I2C bus. Only rev D has a chip there (the
second ADS1115), so an answer means rev D. After that every part is asked for by itself and
reported by itself, so a rev D with a dead part still does everything else, and says which part.

On a rev B no task for any of this is started and no pin a rev B leaves unconnected is driven.

`@info` on the serial port, and the Box Tool, show what was found:

    board=D flashmb=16 adc2=1 motion=1 gps=1 card=0 can=1 heard=0 ridelog=1

## The parts

| Part | Pins | What the firmware does |
|---|---|---|
| Spare inputs, second ADS1115 | first I2C bus, 49h | Two 0 to 5 V inputs, the thermistor input (as millivolts and as ohms), and the 5 V sensor supply, each about 20 times a second |
| Supply | 36 | The 12 V rail after the reverse diode, ten times a second |
| Button | 2 | Pulled up by the pin; pressed reads low. It marks the ride log's rows while it is held. |
| GPS, LC76G | 39 (in), 26 (reset) | Reads the receiver's sentences at 115200 baud: position, speed, course, time, satellites. From 0.12 it is told to report ten times a second (below); before that, once. |
| Motion, LSM6DS3 | second I2C bus (32, 33), 6Ah | +-8 g and +-1000 degrees a second, read 50 times a second |
| Card | 5, 18, 19, 23; switch on 4 | Looked for every five seconds between rides. Rides are written to it as CSV. |
| CAN, TJA1051 | 13, 14; 15 untouched | **Listening only.** Counts frames and remembers the last identifier. Pin 15 is left as the board's pull-up has it, which keeps the transceiver silent whatever the controller does. Nothing decodes the frames yet. |
| AiM output | 25 | The same packets, sent through the pulse generator (RMT) and not UART1, which the GPS receiver now has. Road speed (channel 5) and gear (channel 113) are added when there are any. |
| Flash past 4 MB | | Rides, when there is no card: about an hour and a half |

Two things worth knowing about the choices:

- **The GPS is read from its serial output, not over I2C** as the board was first drawn for. I2C on
  this receiver stretches the clock for up to 200 ms, which would have held up the motion chip on
  the same bus, and others report it locking up. The price is the UART, hence AiM on the pulse
  generator. Setting the receiver to ten fixes a second needs a command, which needs I2C or the
  RX pad. From 0.12 the box sends that one command over I2C, by hand (next section).
- **The image's header says 4 MB of flash** so that it suits both modules, and the partition table
  is the 4 MB one. The firmware asks the chip its real size and keeps rides in whatever lies past
  4 MB. Updates over wifi work the same on both boards.

## Ten fixes a second

The receiver starts at one fix a second and does ten if told: `$PAIR050,100`. Its serial input is
only a test pad on rev D, so the command goes over the second I2C bus. The code is
`m16_lc76g.h`, from Quectel's I2C application note and what others have found on their boards.

- **The box goes by what it counts, not by what the receiver answers.** Position sentences are
  counted in three-second windows. After two slow ones in a row the command is sent; a receiver
  already at ten (the box restarted, the receiver did not) is left alone, and one that has
  restarted by itself is told again.
- **At most five commands per start-up, at least ten seconds apart and further each time.** A second
  command close behind one that worked is reported to restart the receiver, and one driver's
  authors found that many dozens of commands upset it. Nothing is saved in the receiver.
- **The bus is worked by hand for the command.** The receiver is reported to hold the clock for up to
  200 ms and the ESP32's I2C hardware gives up at 13. The motion chip's readings pause for about
  60 ms while it happens, or a second and a half at the very worst.
- **If it never works, nothing is lost:** the sentences come over serial as before, once a second.

`@gps` ends with `hz10=100 asked=1 answer=0`: fixes a second in tenths, commands sent, and how the
last went (0 sent, 1 the bus is held down, 2 no answer, 3 no room, 4 cut short). The Rides page and
the Box Tool show the rate too.

**To settle on a real board:** whether the receiver sends position sentences at the full rate before
it has a fix (if not, the later attempts are there for it), and how far its speed runs behind at ten.

The gear logic is unchanged. On the test road it is right more often at ten a second than at one, and
shows a gear sooner. `gps_time` in a ride file is whole seconds, so ten fixes share one: use `time_s`.

## Gear

The ECU has no speed input and no gear switch. In any one gear with the clutch out, engine speed
divided by road speed is a constant, so the gear is whichever of the gearbox's ratios the bike is
on. `m16_gear.h` is the app's `Gear.kt` again, with the same bins, seeds and tolerances; a test
puts the same ratios through it and through the log viewer's `gear.js` and wants the same gears
out, and another rides the app's own test road.

The gearbox (916, 748, 996, or "learn from riding") and the sprocket teeth are set on the box's
**Rides** page and kept in the box. With a gearbox chosen the gear shows from the first second.
It goes blank below 15 km/h, with the clutch in, between gears and without a fix.

It goes into the ride log, onto the AiM stream, and to a phone or dash in the GPS frame.

## Rides

A ride starts by itself when the ECU is answering and the engine turns, and ends when the ECU has
been silent for three seconds or the engine has stood for ten. One row for every ECU sample, about
30 a second, with the GPS fix, motion, wideband, spare inputs, supply and gear of that moment.

- **Card in:** a file `16M-00007.csv`, in the app's column names with the box's own after them.
  It opens in the log viewer as it is. What has been gathered is written and the card's own
  tables brought up to date once a second, so the key going off costs at most the last second.
- **No card:** the box's own flash, 72 bytes a row in a ring of 4 kB sectors, written every half
  second. When the ring comes round, the oldest ride makes way a sector at a time.
- **A card turning up later:** rides in the flash are copied to it, oldest first, and are then
  no longer listed as the box's.
- **If the card stops taking writes mid-ride,** the ride carries on in flash.

Every record in flash has its own check, and a ride is whatever sound records its sectors hold,
so nothing needs closing and a record cut off half written is simply not there.

The **Rides** page (linked from the live page's Box card) lists rides on the card and in the box
and downloads either as CSV. It is behind the box's wifi password like everything else, and is
not served at all before the box has been set up. **A ride holds where the bike went.**

File names are a counter because the box has no clock. Once the receiver knows the time, rows
that carry a new fix have it in `gps_time`.

Known limits:

- Writing to the box's own flash stops both processor cores for a few milliseconds, and erasing
  a sector (once every two seconds or so while logging) for about 45. The ECU conversation
  tolerates that, but its timing is less even than when logging to a card.
- A download is served by the same task as the live page, which waits while it runs.
- The page's own Record button still makes its own log in the browser, without GPS or gear.

## For a phone, a dash or the page

Four new frames, [link.md](link.md): BOARD, GPS, MOTION, SPARE. An app that does not know them
drops them; the 16M Diag app does today.

## The bench test

The Box Tool and the browser tool show a rev D's own checks once a rev D has answered:

| Check | Passes when |
|---|---|
| Spare inputs and supply | The second ADC answers. With 12 V on the board, the sensor supply is 4.75 to 5.25 V. |
| Motion chip | It answers, and a board lying still reads 1 g |
| GPS receiver | Sentences arrive with good checksums. No fix is needed: indoors there may never be one. |
| CAN | The controller started |
| Ride log in flash | 120 made-up rows written past 4 MB and read back |
| Card | The same on a card, if one is in |
| Button input | A press is seen (with you) |

The serial commands behind them work with or without bench mode, since they only read:
`@board`, `@spare`, `@imu`, `@gps`, `@can`, `@card`, `@gear`, `@log`. `@log test flash` and
`@log test card` write, and need bench mode.

The AiM output on a rev D is checked the way it was on rev B: with the [rig](../rig/README.md),
which reads the packets back byte by byte.

## What has been tested, and how

| | How |
|---|---|
| GPS sentences, the receiver's ten-a-second command against a pretend receiver (slow, refusing, stuck, missing), gear, AiM additions, serial bit timing, ride rows, the ring in flash (wrap-round, a restart, power cut mid-write, a chip that refuses writes, damage) | `firmware/host/extra_test.cpp`, on a desk |
| Gear against the log viewer; a ride file in the viewer's own reader | `firmware/host/viewer_check.js` |
| The flash past 4 MB: found, written to its last sector, read back, found again after a restart; a 4 MB chip left alone | `firmware/host/ring_emulated.py`, on an emulated ESP32 with 4 and 16 MB chips |
| The tools' rev D checks | Against pretend boxes |
| Everything in `src/rev_d.cpp` that talks to a chip: GPS serial and the command on real pins, motion chip, card, CAN, the pulse generator, the second ADC | **Compiled only** |
| Rev B behaviour with this firmware | The engine's own tests, unchanged. **Not yet flashed to the rev B board.** |

`python run_tests.py` runs the first two rows and the tools; the emulator one is run by hand.
