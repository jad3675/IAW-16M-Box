# Test rig

A second ESP32 on a breadboard that is, to a daughter box, everything the box connects to on a
bike: the ECU on the K line, two wideband controllers, and an AiM logger. A program on the
computer drives it, makes the pretend ECU behave and misbehave, and checks what the box does
about it on the diagnostic line and in its AiM output.

**On hardware so far:** the wideband check, on a rev B box on 2026-12-27. Everything to do with K
and AiM has only been run on a desk or in an emulator; see "What has been tested" below.

## The short test: wideband and AiM, no pretend ECU

Most of this rig is the pretend ECU. If all you want to know is that a board's wideband inputs
and its AiM output work, skip it:

| Wire | Parts |
|---|---|
| IO25 to J3 lower (wideband 1), IO26 to J9 lower (wideband 2) | None |
| ESP32 GND to J8 upper (ground), and to J3 upper and J9 upper (the two returns) | None |
| J4 lower (AiM) to IO27 | R7 33 k in the wire; R8 47 k and D1 from IO27 to ground, D1's band at IO27 |

Plug the box's J5 adapter into the computer as well, and press **Just wideband and AiM**, or run
`test --only volts,aimout`. Thirty seconds.

- The wideband half steps five voltages on each input and has the box read them back.
- The AiM half tells the box to send a fixed set of readings (3000 rpm, 16.9 degrees of throttle,
  80 and 23 C, 13.87 V, lambda 1.000) and checks that exactly those arrive, at AiM's rates, every
  checksum good. That proves the output pin, the RS-232 chip, the terminal, the packet format and
  the scaling. It does not prove that readings from a real ECU get that far; the full test does.
- It needs box firmware 0.10 or later, where the test pattern came in.

![Wiring](wiring.svg)

## Parts

| Ref | Part | Notes |
|---|---|---|
| | ESP32 dev board, plain ESP32 (WROOM-32) | Not an S2, S3 or C3: the wideband outputs are the ESP32's two DAC pins, which the others lack. |
| Q1 | Small NPN transistor: 2N3904, 2N2222, BC547 | Pulls K low. It sinks about 25 mA through the box's 510 Ω pull-up. |
| R1 | 1 kΩ | Base resistor. |
| R2, R4, R6 | 10 kΩ | R2 keeps Q1 off while the ESP32 starts. R4 and R6 are the bottom halves of the dividers. |
| R3, R5, R7 | 33 kΩ | 27 k to 39 k will do. |
| R8 | 47 kΩ | 39 k to 56 k will do. |
| D1 | 1N4148, or any small diode | Stops the AiM line taking the pin below ground. Band towards the signal. |

And a 12 V bench supply for the box. It needs to be 11 V or more: K reaches the ESP32 through a
divider that makes 2.8 V of 12 V.

## Wiring

| Box terminal | Goes to |
|---|---|
| J1 +12 V, ground | The bench supply. Nothing on the rig. |
| J8 **K** (lower) | Q1's collector, and R3. R3's other end to GPIO16, and R4 from GPIO16 to ground. |
| | Q1's emitter to ground. Q1's base to R1, R1's other end to GPIO17. R2 from the base to ground. |
| J2 **L** (lower) | R5. R5's other end to GPIO4, and R6 from GPIO4 to ground. |
| J4 **AiM** (lower) | R7. R7's other end to GPIO27; R8 from GPIO27 to ground; D1 from ground (plain end) to GPIO27 (band). |
| J3 wideband 1 signal (lower) | GPIO25 |
| J3 wideband 1 return (upper) | Ground |
| J9 wideband 2 signal (lower) | GPIO26 |
| J9 wideband 2 return (upper) | Ground |
| J8 ground (upper) | The ESP32's GND. One wire; every ground above is this one. |

- **Never wire K, L or AiM straight to an ESP32 pin.** K and L sit at 12 V and AiM swings to
  about 5.5 V either side of ground. The resistors are what make them safe.
- The ESP32 is powered by its USB cable. Do not join its 3V3 or 5V to anything on the box.
- Leave JP1 and JP2 on the box open, and JP3 and JP4 bridged, as the board came.
- The box's own serial port (J5, the adapter you flashed it through) can stay plugged in as well.
  Two of the checks use it.

If you have the chips from the breadboard build of the box to hand, they can be used in place of
the transistor and the dividers: an L9637D for K (its TX to GPIO17, RX to GPIO16, as on the box)
and a MAX3232 for AiM (its receiver's logic output to GPIO27). Tell the rig, since the pins then
work the other way up: **Wiring** in the window, or `wiring --k chip --aim chip`.

## Running it

The easy way is `16M-Rig-Tool.exe` from the [Releases page](https://github.com/jad3675/IAW-16M-Box/releases),
which carries the rig's firmware. It is not signed: Windows may say it does not know it (More
info, Run anyway).

1. Plug the dev board in, start the program, choose the board's port and press **Flash the rig**.
   About twenty seconds. A dev board needs no buttons held; if yours does not answer, hold its
   BOOT button while it starts.
2. Wire it up as above and power the box.
3. **Find them**, then **Run the test**. About two and a half minutes. Click a line to read what
   it found in full. **Save results** writes them to a text file.
4. **Drive it by hand** turns the sliders into the ECU's readings and the two wideband voltages,
   and shows what the logger end is reading back. Connect the phone to the box at the same time
   and it is a bike on the bench: the app reads the pretend ECU through the real box.

From source, with Python 3.10 or later:

```
pip install -r requirements.txt
pio run -d firmware && python build.py --gather    # only for "flash"; needs PlatformIO
python -m rigtool                                  # the window
python -m rigtool flash --rig COM5
python -m rigtool test                             # every check; --auto leaves out the two that need you
python -m rigtool test --only find,aim,values --report .
python -m rigtool set --rpm 6000 --throttle 35 --water 95 --wb1 2.1
python -m rigtool watch
python -m rigtool wiring --measure                 # the wideband outputs as your meter reads them
```

The ports are found by asking each one what it is. `--rig COM5 --box COM7` says so outright.

## Watching the AiM output byte by byte

**Watch the AiM output** in the window (or `python -m rigtool aim --pattern`) shows every byte that
leaves the box's AiM terminal, as it arrives, and checks it against AiM's own description of the
format ("AiM ECU protocol", PROT_UART): 19200 baud, 8 bits, no parity, one stop bit; five bytes a
packet, which are the channel, A3h, the value's high byte, its low byte, and the sum of those four.

The top half lists all fifteen channels in AiM's table, with the last packet seen on each, what it
reads once scaled AiM's way, how often it came and how often AiM says it should. The six the box
sends (1 RPM, 17 coolant, 33 battery, 45 throttle, 97 intake air, 105 lambda) go green when the
channel, the sum and the rate all agree with the table. The bottom half is the raw stream; a byte
that belongs to no good packet is shown in red and counted, not dropped.

With the box's own port (J5) chosen, the box is asked for its test pattern, so there is something to
see with no ECU. With "none" chosen for the box, it shows whatever the box is sending by itself.
This needs rig firmware 1.1: press **Flash the rig** once after updating the tool.

## The checks

| Check | What the rig does | What the box must do |
|---|---|---|
| Rig answers | | |
| Box answers on its own port | | Needs J5 plugged in. Gives the box's version for the report. |
| K line resting high | Looks at K | Pull it up to 12 V. |
| Box finds the ECU | Key on: announces itself at 1200 baud | Send 0F AA CC with 85 to 131 ms between, then ask for readings. |
| L wire carries the handshake | Counts falling edges on L | Put the same bytes on L as on K. |
| Only allowed bytes, in step | Counts every byte for five seconds | Never 8Eh or 8Fh, nothing an ECU has no use for, one request per 4.1 ms tick. |
| AiM stream well formed | Reads the AiM terminal | Every packet's sum right; engine speed and throttle ten times a second, battery five, temperatures two. |
| ECU values reach the logger | Four states of the engine, idling to flat out | Every value in the stream exactly what the ECU gave. |
| Engine speed never read in two halves | Changes the 16-bit speed between its two bytes being read | Notice and read again. Only 3000 or 4000 rpm may ever arrive, never a mixture. |
| Missing replies ridden out | Leaves one request in fifty unanswered | Keep the readings coming. |
| Silent ECU noticed and found again | Stops answering, then starts | Stop the stream (the logger then shows the channels as lost, not frozen), and pick up again. |
| Key off and on | ECU off for three seconds | Find it again, by the handshake. |
| Dead line not taken for an ECU | Answers FFh to every byte, as a floating line reads | Send the logger nothing. |
| Wideband 1 reaches the logger | Three voltages on wideband 1 | Lambda in the stream, moving with the voltage. Skipped unless wideband 1 is calibrated in the app. |
| Wideband inputs read true | Five voltages on each input, the two going opposite ways | Read them, through bench mode on J5. Needs J5 plugged in. |
| AiM output, test pattern | Reads the AiM terminal with the pretend ECU off | Send its fixed test readings when told to over J5. Firmware 0.10 on. |
| Box and ECU powered together | Comes on when the box does, announces once | Catch the announcement and connect first time. You switch the 12 V. |
| A test from the phone | Waits for a test command, says it passed | Pass it on. You run it from the app. |

The rig's wideband outputs are the ESP32's DAC: 0 to about 3.2 V, and only about right. Out of
the box "Wideband inputs read true" allows a tenth either way. Measure the outputs once with a
meter (**Wiring**) and it tightens to 3%.

Every run's full conversation with the rig and the box is kept in
`%LOCALAPPDATA%\16M Rig Tool\logs`.

## What has been tested, and how

- **The rig's ECU against the box's protocol engine**, the same `m16_box.cpp` the box runs, in
  simulated time (`firmware/host/rig_host.cpp`): connecting, values through to AiM packets,
  losing and finding, dropped replies, a noisy line, torn reads, actuator tests, the engine
  turning. With the box's second look at the engine speed taken out, the torn-read test fails,
  as it should.
- **The control program against both**, in real time on a pretend wire
  (`firmware/host/rig_desk.cpp`): every automatic check passes on a good box, and leaving off
  the K, L or AiM wire fails the right check and skips what depends on it. With the box's
  temperature scaling put one degree out, "ECU values reach the logger" fails and names the
  channels. `python run_tests.py` runs these; `--full-rig` runs all of them.
- **The window**, driven by a script on a Linux desktop with nobody at it: finding the ports,
  a whole run, and by hand. Not on Windows.
- **The firmware as built for the ESP32**, in Espressif's emulator (`firmware/host/emulated.py`):
  it starts, announces itself on the K port, takes the handshake, answers requests within about
  5 ms, counts an 8Eh without answering it, and decodes AiM packets on the AiM port. Flashing a
  blank emulated chip with `rigtool flash` and starting what was written worked too.

**On a real rev B box, 2026-12-27:** "Wideband inputs read true" passed. Input 1 read
0.932 x + 89 mV and input 2 0.945 x + 55 mV, each straight to 4 mV or better. The slope and offset
are this ESP32's DAC, which had not been measured with a meter; the straightness is the box's.

Not tested, because an emulator has no pins: the transistor and dividers, which way up the two
serial pins need to be, the L input, and the box's line drivers and RS-232 chip, which
are the things the rig exists to test.

## Files

| | |
|---|---|
| `firmware/lib/rig/rig_ecu.h` | The pretend ECU. Plain C++, the clock passed in. |
| `firmware/lib/rig/rig_aim.h` | The logger's end of the AiM stream. |
| `firmware/lib/rig/rig_core.h` | The line watching and the commands. The command list is at the top. |
| `firmware/src/main.cpp` | The ESP32's pins around those three. |
| `firmware/host/` | The desk tests and the desk bench. |
| `rigtool/` | The control program: one package, command line and window. |
| `build.py` | Gathers the firmware and packs the exe. |
| `make_wiring.py` | Draws `wiring.svg`. |
