# 16M Box

A diagnostic box for bikes with the Weber-Marelli IAW 1.6M ECU (Ducati 748, 916, 996 and relatives),
and the companion of the [16M Diag](https://github.com/jad3675/IAW-16M-Diag) Android app.

A small ESP32 board that plugs into the bike's 3-pin diagnostic connector in place of the KKL
cable. It holds the conversation with the ECU itself and passes the results on by radio, so the
phone is no longer in the timing path and nothing hangs off its USB port. It can also log one or
two wideband controllers beside the ECU's values, serve a web page to a phone with no app, and
feed an AiM logger.

**Status: it runs on a bike.** The first rev B board passed its bench test on 2026-12-23 and was on the
owner's 916 the same afternoon: it found the ECU, and its wifi page showed live readings with the
engine running, as the water went from 21 to 33 °C. That is one bike, in a garage. It has not been
ridden with, and the list of what is still unknown is [below](#not-yet-known).

## Where it stands

| Piece | State |
|---|---|
| Wiring diagram and parts list | [docs/hardware.md](docs/hardware.md) |
| Bluetooth link definition | [docs/link.md](docs/link.md) |
| Protocol engine: announcement, handshake, polling, tests, 8E/8F refusal | Tested against `SimEcu`. Connects to and reads a real 916; tests and fault clearing not yet tried on one |
| Wideband: two differential inputs, calibration held in the box | Engine and link tested; all four inputs read right on the first board |
| AiM output, `PROT_UART` | Packets tested against AiM's document; rests at -5 V on the first board; never on a logger |
| Wifi page and first-run setup | Setup and live readings worked on the bike with firmware 0.5 or 0.6. The full page of 0.7 is tested in a browser against the engine and a pretend ECU, not yet on a board |
| App: Box button, session through the box, lambda on the Live tab, in logs and by map cell | Tested through the real firmware built for the desktop; the Bluetooth layer itself has never run |
| Printed circuit board | Rev B, assembled complete by JLCPCB. Arrived 2026-12-22: 5 boards, 2 assembled. [pcb/](pcb/README.md). Rev C (GPS, motion, USB-C, 16 MB) is drawn, not ordered: [pcb-c/](pcb-c/README.md). Rev D (rev C with two sealed plugs in place of the terminals, CAN, 5 V and spare inputs) was ordered on 2026-12-27 and has not arrived: [pcb-d/](pcb-d/README.md) |
| Firmware for rev D: GPS, motion, card and flash ride log, gear, spare inputs, CAN listening | Written in 0.11 and 0.12, one image for both boards. Sums and formats tested on a desk, the flash code on an emulated chip, the rest compiled only. No rev D board exists yet. [docs/rev-d-firmware.md](docs/rev-d-firmware.md) |
| K and L lines | Researched: the 1.6M listens on L and answers on K, and diagnostic tools need both connected. The board drives both. [docs/hardware.md](docs/hardware.md#the-l-wire) |
| Case | Drawn, not yet printed: ASA tray, lid and plug, print files in [case/](case/README.md) |
| A box on a bench, then on the bike | Both done once. First power-up steps in [docs/hardware.md](docs/hardware.md#rev-b-board-first-power-up) |

## What the firmware does

- **Owns the timing.** It listens for the ECU's power-on announcement (`55 B0 80 80 80 85` on a
  996), sends `0F AA CC` at 1200 baud with 108 ms between bytes, then polls at 7812.5 baud. Each
  request goes out the moment the previous reply is in, which leaves about 1.5 ms to spare before
  the ECU's next 4.096 ms tick, so a request costs one tick. Against the simulator's tick that is
  30 samples a second; the phone on the cable manages about 15.
- **Does not depend on hearing the announcement.** If it boots too late to catch it, it handshakes
  anyway. If it restarts by itself, it first looks for an ECU still in diagnostic mode.
- **Stamps each sample** with its own microsecond clock at the first reply of that sample. The app
  uses that clock for row times, so radio delay does not smear a log.
- **Sends raw ECU bytes** to the app, not scaled values. What a byte means stays in the app's `Model.kt`.
  For the page and the AiM stream the box has to scale for itself (`m16_scale.h`); a test checks
  that file against the app's, value by value.
- **Finds the ECU again** after a loss (cranking on a weak battery, kill switch) without being asked.
- **Refuses 8Eh and 8Fh**, and every other test code the app does not list. See below.
- **Will not ask for test mode while the engine is turning.** It reads the ECU's own status first.
- **Logs wideband voltages and nothing more.** They ride beside each sample. Nothing about them
  goes to the ECU.
- **Finds out which board it is on.** One image runs on rev B and rev D. On a rev D it reads the
  GPS receiver, the motion chip, the spare inputs and the supply, works out the gear, listens on
  CAN without ever transmitting, and records every ride by itself to a card or, without one, to
  its own flash. On a rev B none of that is started. [docs/rev-d-firmware.md](docs/rev-d-firmware.md)

### The line guard

Every byte the box sends to the ECU goes through one function, `Box::put`, which asks
`LineGuard::allowed`. What it lets through:

| When | Bytes |
|---|---|
| 1200 baud | `0F`, `AA`, `CC` |
| 7812 baud, polling | `01` to `30`, and `AA` to enter test mode |
| Test mode entered | `80 81 82 83 84 86 87`, and `FF` to leave |
| Test running | `FF` to cancel |

8Eh and 8Fh are excluded twice: they are not in the test list, and the guard rejects them by name
before it looks at any list. `static_assert`s in `m16_guard.h` fail the build if an edit ever lets
them through. The tests then check the line itself: every byte that reaches the simulated ECU,
with a phone sending random commands, is compared against an allow-list written separately in the
test.

## Using it

**First, once: set it up.** A new box has its wifi on and takes no commands. Join the network
named `16M Box` and four characters with the password `16m-setup`, and open `http://192.168.4.1/`.
It shows one page, which asks for a six-digit code and, if you like, a name. Save, and the box
restarts as yours. That code is its Bluetooth passkey, and its wifi password is `16m-` followed
by the code. Write it on the box.

Until that is done the default password guards nothing that matters: the box shows readings and
refuses tests, fault clearing and calibration, over any link. The app says so, and how to fix it,
instead of asking for a passkey that does not exist yet.

**The app.** Ignition on, tap **Box**. The first time, Android asks for the passkey: the code you
chose. After that the app is the same as on the cable. On the desk the box gives it twice the
sample rate.

**Wideband.** On the app's Tests tab, choose the controller on each input: AEM X-Series, Innovate
at its factory setting, or two points from any other controller's manual. The app sends the choice
to the box, which keeps it for the page and the AiM stream. Lambda shows on the Live tab, goes
into the log as `lambda_1` and `lambda_2` with the raw volts beside them, and fills a map of
measured lambda by fuel-map cell. A voltage outside the controller's calibrated span is logged as
volts with no lambda, since controllers park their output there to say "not ready".

**The wifi page.** At `http://192.168.4.1` once the box is set up; any other address there leads to
it. From firmware 0.7 it does most of what the app does, on any phone or computer:

| | On the page |
|---|---|
| Live | Every reading the app shows, with a trace behind each, a large graph on a tap, and Hold |
| Record | Logs in the app's format, kept in the browser until saved or deleted; time, fuel, spark and lambda by map cell; your chip image |
| Log viewer | The app's own, stored in the box, so it opens with no internet: traces, the 3D map, a chip against a log. No road map |
| Faults | Present and stored, and clearing them |
| Tests | The actuator tests, throttle setup with the sweep, wideband choice, and the mixture screw and coils from a chip that reports them |
| Settings | Which ECU (Ducati 1.6M, MV Agusta, Ducati 1.5M) and map grid |

What it cannot do: road speed, position, lean and the phone's own barometer, because browsers give
those only to pages loaded over HTTPS; recording with the screen off; and comparing two logs. It
speaks the same frames as the app, so the same rules hold: nothing is sent with the engine turning,
8Eh and 8Fh never, and tests are locked if the ECU's part number is another kind's than the one
chosen. Anyone with the wifi password can run a test, as anyone with the code can from the app.

A short press of the board's BOOT button turns the wifi off or on, and the box remembers.

**AiM.** In Race Studio set the ECU to manufacturer `AIM`, model `PROT_UART`. The box sends engine
speed, throttle angle and lambda ten times a second, battery five times, water and air
temperature twice. Throttle angle comes from the stock sensor characteristic, not from a chip
image. Nothing is sent while the box has no ECU, so the logger shows the channels as lost and
not frozen.

### Flashing and testing a new board

`16M-Box-Tool.exe` in Windows does both, with the firmware packed in: see [tool/](tool/README.md).
The exe and the firmware `.bin` for each version are on the
[Releases](https://github.com/jad3675/IAW-16M-Box/releases) page, built by GitHub from this repo.
It checks the K driver, the ADC and the radios by itself, then walks through what needs a meter, a
jumper or a pair of eyes.

### Updating the firmware

The first load goes in through J5. From firmware 0.4 on, the rest can go over the box's own wifi:

1. Build it with `pio run`. The file is `firmware/.pio/build/box/firmware.bin`. Have it on the
   phone or computer before joining the box's wifi, which has no internet.
2. Join the box's wifi, open `http://192.168.4.1/update`, choose the file, tap Update. Engine off.
3. Leave the power on until the page says it is done: a restart, then about 15 seconds.

Or, from a computer on the box's wifi:

    curl -H "X-16M-Update: 1" --data-binary @firmware.bin http://192.168.4.1/update

The new image goes into a second slot and the running one is left alone. The box checks that the
file is its own firmware, that all of it arrived and that its checksum is right, and only then
switches. The new firmware is on trial until its wifi page has been up and the box has run for 15
seconds; if it crashes or loses power before that, the bootloader starts the old one again. Settings
and paired phones are kept. It refuses while the engine is turning, while a test is running, and
on a box that has not been set up. Whoever has the wifi password can update the box.

An update that settles but breaks the wifi page later still needs J5.

**BOOT button.** Short press: wifi page on or off. Held five seconds: forget every paired phone,
the code and the name, and go back to being a new box. That is also the way back in if the code
is lost. Press it after the board has started, not while it is powering up.

## Building and testing

Get the app's source too, which the tests run against:

    git clone --recurse-submodules https://github.com/jad3675/IAW-16M-Box
    # or, in a clone made without it:
    git submodule update --init

Then every test that needs no hardware:

    python run_tests.py           # about three minutes: the engine tests run in real time
    python run_tests.py --quick   # without the app's side

| Test | Needs |
|---|---|
| The engine alone, in simulated time (`m16box-host --selftest`) | a C++ compiler |
| The wifi pages, and that their logs match the app's and open in its viewer | Node |
| The Windows tool | Python, `pip install -r tool/requirements.txt` |
| The engine and both ends of the Bluetooth link, against the app's simulated ECU | a C++ compiler and a JDK |

The last one lives in the app's repo, beside the app's half of the link, and looks for the
firmware here. When a change touches both ends, change both, then move `app/` to the new commit.

For the ESP32, with [PlatformIO](https://platformio.org):

    cd firmware
    pio run                 # build
    pio run -t upload       # flash over USB
    pio device monitor      # what the box is doing, in words

Last compiled with platform `espressif32` 9.0.0 (Arduino core 4.0) and NimBLE-Arduino 2.6.0, both
pinned in `platformio.ini`. The image is 1.26 MB, which needs the `min_spiffs` partition layout
the project selects.

## Layout

| Path | Contents |
|---|---|
| `firmware/lib/m16box/` | Plain C++, no ESP32 in it. `m16_box.cpp` is the protocol engine, a port of `Ecu16M.kt` and `LivePoller`. `m16_guard.h` is the line guard, `m16_proto.h` the link, `m16_scale.h` the scaling, `m16_aim.h` the AiM stream, `m16_text.h` the page's line format. |
| `firmware/src/main.cpp` | ESP32 glue: UART2 to the line driver, the ADC, Bluetooth, wifi, the AiM UART, LED and button. |
| `firmware/web/` | The wifi pages. `m16.js` is the page's half of the link and the meanings, `app.js` the drawing, `pack.py` compresses them and the app's log viewer into the firmware, and `node web/sim.js` serves the page on a desk with a pretend ECU behind the real engine. |
| `firmware/host/host_main.cpp` | The engine built for a desk, for the tests above. |
| `tool/` | The flashing and bench-test program, a Python package, and `build.py` that packs it into an exe. |
| `rig/` | [A test rig](rig/README.md): a second ESP32 on a breadboard that plays ECU, wideband controllers and AiM logger to a box, and the program that drives it. |
| `case/` | The printed case: STLs, the model they came from, and how it goes together. |
| `docs/` | Hardware, link, wiring diagram, enclosure, and [the plan for rev C](docs/rev-c.md). `docs/make_wiring.py` redraws the diagram. |
| `app/` | The [16M Diag](https://github.com/jad3675/IAW-16M-Diag) app at a fixed commit, as a git submodule. The tests use it, and the build takes the log viewer and chip reader from it. |
| `run_tests.py` | Every test that needs no hardware. |
| `pcb/` | KiCad 9 schematic and board, Gerbers, JLCPCB order files, parts list, and the scripts that build them. |
| `pcb-c/` | The same for rev C: drawn, not ordered or built. [pcb-c/README.md](pcb-c/README.md) |
| `pcb-d/` | The same for rev D: ordered, not yet here. [pcb-d/README.md](pcb-d/README.md) |

## Not yet known

Only hardware can answer these. What the first run did answer is in the table at the end of
[docs/hardware.md](docs/hardware.md).

- Whether the box boots in time to hear the announcement, keeps step with the ECU's tick on a real
  UART, and survives cranking. It connects; the log that would show the rest was not kept. Whether
  K alone would do is a separate question: the box drives L as well, and every source found says L
  is required.
- Whether tests and clearing faults work on a real ECU through the box.
- Whether Bluetooth holds from where the box sits with the engine running, and whether wifi and
  Bluetooth share the one radio well enough to run both at once.
- Whether an update over wifi goes through on a real board. The upload rules pass their tests, and
  the slot switch and the fall-back after a crash or a power cut were run in an ESP32 emulator, but
  the emulator has no wifi.
- Whether an iPhone stays joined to a network with no internet behind it without being told to.
- Whether pairing behaves as written on your phone. Android's handling of a first write to a
  protected characteristic varies between versions.
- The wideband reading against a meter. The dividers are 0.1% parts but nothing has been calibrated.
- Mixture lag. A lambda reading describes fuel injected some tenths of a second earlier, further
  back at low speed. The log does not shift it; the per-cell lambda map is honest in steady running
  and smeared in transients.

## History

The box grew up inside the app's repo and moved here on 2026-12-22, commits included. Commit numbers
quoted elsewhere from before that are the app repo's. MIT licence, as before.
