# 16M Box Tool

Flashes a new daughter box through J5 and bench-tests it. Windows, one file, nothing to install:
double-click `16M-Box-Tool.exe` for the window, or give it a command in a terminal.

    16M-Box-Tool ports
    16M-Box-Tool flash [--port COM5] [--erase] [--file firmware.bin] [--baud 115200]
    16M-Box-Tool test  [--port COM5] [--auto] [--only adc,led,wb1] [--report results.txt]
    16M-Box-Tool test  --list
    16M-Box-Tool log   [--port COM5]

Get it from the repo's [Releases](https://github.com/jad3675/IAW-16M-Box/releases): each one is named
for the firmware version the exe carries, and has that firmware as a `.bin` beside it for updating
over wifi. GitHub builds both on every push that touches the firmware or the tool, after the tests pass
(`.github/workflows/tool.yml`).

The exe is not signed, so Windows may say it does not know it: More info, Run anyway.

## Wiring

12 V into J1, no bike. A 3.3 V USB-serial adapter to J5: GND to pin 1, adapter RX to pin 2,
adapter TX to pin 3, and its VCC left off. Pin 1 is at the antenna end.

## Flashing

Click Flash, then do what the panel says: hold BOOT, tap RESET, let go. It listens to what the chip
says as it starts, so it knows whether each step worked and waits as long as it takes. If nothing
comes, it says which wire to look at. Afterwards it has the chip restart itself, and asks for a tap
of RESET if that did not take.

## What the test covers

Tick the checks to run, or double-click one to run it alone. "Not passed yet" ticks what is left.

On a rev D board (firmware 0.11 on) seven more checks appear once the box has answered: spare
inputs and supply, motion chip, GPS receiver, CAN, the ride log in flash, the card, and the button
input. On a rev B they are not shown, not run and not in the results. What each wants is in
[../docs/rev-d-firmware.md](../docs/rev-d-firmware.md#the-bench-test).
The first always runs. Results stay in the table until another board answers, and Save results
writes the latest of each with the time it was run.

| Check | How | Covers |
|---|---|---|
| Box answers | by itself | module, flash size, firmware version |
| Wideband ADC | by itself, for five seconds | U3, I2C pull-ups. Fails if the chip drops out at all; firmware 0.6 also counts retries and lost readings since it started . **Firmware 0.6 to 0.8 fail this check on a good board**: about one look in ten wrongly came up empty. A line reading `... 0 retried, 0 lost` with FAIL is that fault, not the chip. Fixed in 0.9 |
| K driver, echo and levels | by itself | U1, R1: bytes out and back at both speeds |
| Wifi and Bluetooth | by itself | the box's network is up, it can hear others, Bluetooth is advertising |
| Supplies | meter | U2, D1, D2 |
| K and L high, then low | meter | R1, R3, JP3, JP4, and **U5, the L driver, which the box cannot hear** |
| LED, BOOT button | look, press | D3, SW2 |
| Wideband inputs | one jumper, 3.3 V from J5 pin 6 to each of four terminals in turn | R4 to R11 |
| AiM output | meter | U4 and its capacitors; the resting level only, not the data |
| Wifi seen by a phone | phone | antenna |

Not covered: a real ECU, and J6's button and LED.

The test uses the firmware's bench mode (0.5 and later), lines beginning with `@` on the serial
port. It stops the ECU conversation, refuses to start while an ECU is answering, sends nothing the
line guard would not let through, and ends by itself two minutes after the last command.

While it waits for an answer the tool keeps the box in bench mode, and turns it back on if it ended.

## The log

Everything said both ways is timed and saved as it happens, whether or not anything goes wrong, in
`%LOCALAPPDATA%\16M Box Tool\logs`. Find the log file opens the folder. The last 50 are kept. The
window leaves out the repeated questions of the LED, button and wideband steps; the file has them.

## The same job in a browser

`web/` is this tool again as a page for Chrome or Edge, which can reach a serial port. Nothing to
install. The copy people use is at <https://garage.perpetual-obsolescence.tech/16m/box/tool/>.

It flashes with Espressif's [esptool-js](https://github.com/espressif/esptool-js) (Apache 2.0, in
`web/vendor/`), through the chip's own loader in ROM and not esptool's helper program, at 115200 baud:
about two and a half minutes. "Clear the box's settings" writes over the settings area; it does not
erase the whole chip as the exe's option does. The checks are `checks.py` again in `web/bench.js`,
and take 4 or 16 MB of flash, so rev C passes.

```
python web/gather.py                      # after pio run and build.py's gathering: firmware beside the page
cd web && python -m http.server           # then http://localhost:8000
node web/test/bench.test.js               # the checks against a pretend box; run_tests.py runs this
node web/test/page.test.cjs               # the page in Chrome: a pretend box, then flashing an emulated ESP32
python web/publish.py ../../IAW-16M-Site  # copy the page and firmware into the site repo
```

The page test needs Playwright, Chrome and Espressif's QEMU; its header says where it looks. The
emulator has no radio, so the real firmware stops there once it starts Bluetooth: the flashing is
tested to the firmware's first line, and the checks only against the pretend box. **Not yet run
against a real board.**

## Building the exe

On Windows, after `pio run` in `../firmware`:

    pip install -r requirements.txt pyinstaller
    python build.py

`python -m boxtool` runs it from source once `build.py` has gathered the firmware, and
`python -m unittest` runs its tests.

The code here is MIT like the rest of the repo. The exe also contains Espressif's
[esptool](https://github.com/espressif/esptool), which is GPL 2 or later, so the exe as a whole is
passed on under those terms.

## New firmware into an existing exe

`build.py` needs Windows. To put a new firmware build inside an exe that already exists, on any
computer with Python:

```
python repack.py dist/16M-Box-Tool.exe new.exe
```

It takes the four files from `tool/firmware/` (or a folder given as a third argument), copies
everything else in the exe through untouched, and checks its own result by reading it back. Use
it only when the program's own Python code has not changed since the exe was built.
