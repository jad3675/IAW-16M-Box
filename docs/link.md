# Daughter box: the link

Version 1. The box's end is `firmware/lib/m16box/m16_proto.h`; the phone's end is
[`core/src/main/kotlin/m16/core/BoxLink.kt`](https://github.com/jad3675/IAW-16M-Diag/blob/main/core/src/main/kotlin/m16/core/BoxLink.kt) in the app. The tests run one against the other.

## Bluetooth LE

| | UUID | Use |
|---|---|---|
| Service | `e4d29d50-f45e-4ff9-a9b4-48d164aeaef1` | Advertised. The name is `16M Box` and the last four digits of the board's address. |
| Stream | `e873a841-807e-4e93-8097-3bfb1b59e83a` | Notify. Box to phone, one frame per notification. |
| Command | `a08bc70a-4678-4907-ae5f-c47f1f97246d` | Write. Phone to box, one frame per write. Needs a paired, authenticated link. |

- **Every frame is 20 bytes or fewer**, so the link works before any MTU negotiation.
- **Multi-byte values are little-endian.**
- **Reading is open, commanding is not.** Anyone in range can subscribe to the stream and watch
  engine speed. Writing a command (which includes running the fuel pump and firing the coils)
  or setting a calibration needs a phone paired with the box's six-digit passkey. The passkey is
  the code the owner chose on the box's setup page. A box that has not been set up says so in
  STATUS, cannot be paired with, and answers tests and calibration with NAK "not set up". Holding
  the BOOT button for five seconds forgets all paired phones and the code.
- The box asks for a 15 to 30 ms connection interval. The phone decides. On Android,
  `requestConnectionPriority(CONNECTION_PRIORITY_HIGH)` gets the short end.

## Wifi

The same frames, for the box's own page and anything else on its network. The wifi password is `16m-`
and the owner's code, so whoever has joined could have paired.

| | |
|---|---|
| `GET /link` | Server-sent events. Each is one or more frames as hex, separated by commas. |
| `POST /command` | One command frame as hex in the body, with the header `X-16M: 1`, which a page from elsewhere cannot send. 204 when it has been passed on; the answer comes as a frame. |
| `GET /events` | The readings as lines of text, the first columns of the app's log, for anything that wants them simply. |

Up to three can listen at once, over either. Phones on Bluetooth and wifi hear each other's answers,
so take only VARS that carry your own tag: the app counts from 1, the page from 128.

## Box to phone

### 01 SAMPLE, 15 bytes

Sent for every pass of the poll, about 30 a second.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `01` |
| 1 | 2 | Sequence number. A gap means frames were lost on the way. |
| 3 | 4 | Box clock in microseconds when the first reply of this sample arrived. Wraps every 71.6 minutes. |
| 7 | 2 | Engine speed word (requests 01, 02), as the ECU gave it |
| 9 | 2 | Injector time word (requests 03, 04) |
| 11 | 1 | Throttle (request 09) |
| 12 | 1 | Request code of the extra value in this sample |
| 13 | 1 | Its value |
| 14 | 1 | Flags: bit 0 speed word was read twice because it moved, bit 1 the same for injector time, bit 2 a request had to be retried |

The extra value follows the app's own rotation: spark advance every other sample, and water
temperature, battery, status, air temperature, barometer and throttle trim taking turns between.

Values are raw. Scaling is `Scale` in `Model.kt`, and `BoxLive` turns frames into `LiveData`.

**Time.** The box's clock is the one that saw the ECU, so differences between samples should come
from it. To place samples on the phone's clock, keep the smallest value of (phone arrival time
minus box time) seen so far and add it: radio delay only ever makes a frame late.

### 02 STATUS, 15 bytes

Sent on every change of state, every two seconds otherwise, and in answer to HELLO.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `02` |
| 1 | 1 | State: 0 starting, 1 listening for the announcement, 2 handshake, 3 polling, 4 test, 5 ECU lost, 6 line fault |
| 2 | 1 | Flags: bit 0 announcement heard, bit 1 its checksum was wrong, bit 2 the box hears its own bytes, bit 3 the box restarted by itself (not a power-up), bit 4 the box has not been set up |
| 3 | 1 | Link version (1) |
| 4 | 2 | Firmware version, major then minor |
| 6 | 6 | The announcement, if heard |
| 12 | 1 | Times the ECU has been found since the box started |
| 13 | 2 | Box uptime in seconds. Going backwards means the box restarted: start the clock mapping again. |

**Line fault** means the box sent bytes and did not hear them come back. On one wire it always
should. No 12 V at the line driver, or the line is held.

### 03 VARS, up to 19 bytes

| Offset | Size | |
|---|---|---|
| 0 | 1 | `03` |
| 1 | 1 | Tag from the request. `00` is the sweep the box sends by itself each time it finds the ECU. |
| 2 | 1 | Number of pairs that follow, 1 to 8. Bit 7 set: more of this answer in the next frame. |
| 3 | 2 each | Request code, value |

### 04 TEST, 5 bytes

| Offset | Size | |
|---|---|---|
| 0 | 1 | `04` |
| 1 | 1 | Test code |
| 2 | 1 | 1 running, 2 passed, 3 failed, 4 cancelled, 5 no answer to the test mode request, 6 test code not echoed, 7 timed out, 8 not attempted because the engine is turning |
| 3 | 1 | Last byte from the ECU |
| 4 | 1 | 1 if there was one |

After a test the ECU warm-resets. The box finds it again and sends a fresh sweep.

### 05 STATS, 12 bytes

Every thousand requests, about every four seconds.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `05` |
| 1 | 2 | Requests timed |
| 3 | 2 | Mean time from one reply to the next, microseconds. One ECU tick is 4096. |
| 5 | 2 | Longest |
| 7 | 1 | Requests that got no reply |
| 8 | 1 | 16-bit values read twice |
| 9 | 1 | Frames the box dropped because the radio could not keep up |
| 10 | 2 | Samples sent |

### 07 WIDEBAND, 8 bytes

Sent just ahead of each SAMPLE when the box has a wideband ADC, carrying the same sequence number.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `07` |
| 1 | 2 | Sequence number of the SAMPLE that follows |
| 3 | 2 | Input 1, millivolts at the controller's output, signed |
| 5 | 2 | Input 2 |
| 7 | 1 | Bit 0, bit 1: that input has a reading no more than 150 ms old |

Volts, not lambda: the app applies its own calibration, so a log can be re-read if a calibration
turns out wrong. A sample whose WIDEBAND frame was lost simply has no wideband columns.

### 08 CAL, 17 bytes

The calibration the box holds, sent in answer to HELLO and SET_CAL. Eight bytes for each input:
millivolts, lambda × 1000, millivolts, lambda × 1000. All zero means none. The box uses it for the
wifi page and the AiM stream; lambda is only given between the two voltages, with 25 mV of slack.

### 09 BOARD, 15 bytes

From firmware 0.11, on a rev D board, once a second. What the board has and what it is doing.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `09` |
| 1 | 2 | Parts found, a bit each: 0001 second ADC (this is what makes it a rev D), 0002 motion chip, 0004 GPS receiver heard, 0008 card in, 0010 CAN listening, 0020 room in flash for rides, 0040 a CAN frame heard |
| 3 | 1 | Flash size, MB |
| 4 | 1 | Gearbox: 0 learn from riding, 1 916, 2 748, 3 996 |
| 5 | 2 | Front and rear sprocket teeth |
| 7 | 1 | Ride log: 0 not recording, 1 to the card, 2 to the box's flash |
| 8 | 2 | Ride number |
| 10 | 2 | CAN speed, kbit/s |
| 12 | 2 | CAN frames heard, low 16 bits |
| 14 | 1 | Rows the ride log had to drop, up to 255 |

### 0A GPS, 19 bytes

On a rev D, as each fix arrives from the receiver: ten times a second from firmware 0.12, once the
receiver has been told to (the first ten seconds or so, and all of 0.11, are once a second).

| Offset | Size | |
|---|---|---|
| 0 | 1 | `0A` |
| 1 | 1 | Bit 0: the receiver has a position. Clear: the rest is the last one it had. |
| 2 | 4 | Latitude, ten-millionths of a degree, signed |
| 6 | 4 | Longitude, the same |
| 10 | 2 | Speed, 0.01 km/h |
| 12 | 2 | Course, 0.1 degree from north |
| 14 | 1 | Satellites in use |
| 15 | 1 | HDOP, tenths |
| 16 | 1 | Gear, 1 to 6, or 0 for not known |
| 17 | 2 | Height above sea level, metres, signed |

### 0B MOTION, 13 bytes

On a rev D, five times a second. Axes are the chip's own, as it sits on the board.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `0B` |
| 1 | 6 | Acceleration x, y, z, thousandths of g, signed |
| 7 | 6 | Rotation x, y, z, tenths of a degree a second, signed |

### 0C SPARE, 12 bytes

On a rev D, once a second.

| Offset | Size | |
|---|---|---|
| 0 | 1 | `0C` |
| 1 | 1 | Bit 0: the spare inputs are being read. Bit 1: the button is down. |
| 2 | 4 | Spare inputs 1 and 2, millivolts at the plug, signed |
| 6 | 2 | The thermistor pin, millivolts (3.3 V through 4.7 k, the sensor to ground) |
| 8 | 2 | The 5 V sensor supply, millivolts |
| 10 | 2 | The box's own supply, millivolts |

### 06 NAK, 4 bytes

| Offset | Size | |
|---|---|---|
| 0 | 1 | `06` |
| 1 | 1 | The command refused |
| 2 | 1 | Its tag or test code |
| 3 | 1 | 1 not allowed, 2 busy with a test, 3 no ECU, 4 malformed, 5 the box has not been set up |

## Phone to box

| Frame | Bytes | |
|---|---|---|
| HELLO | `10` | Send a STATUS and a CAL now. |
| READ_VARS | `11`, tag, 1 to 16 request codes | Each code must be `01` to `30`. Answered with VARS carrying the tag (1 to 255). Faults, the part number and the mixture screw readout are all read this way. |
| RUN_TEST | `12`, test code | Only `80 81 82 83 84 86 87`. Anything else, 8E and 8F included, gets NAK "not allowed" and nothing is sent to the ECU. |
| CANCEL_TEST | `13` | Stops a running test. |
| SET_CAL | `14`, input (0 or 1), mV, lambda × 1000, mV, lambda × 1000 | Sets and stores one input's calibration. All zero clears it. Answered with CAL. |

One command is taken per sample, so a 16-value read puts a gap of about 70 ms in the stream.

## Changes

A phone should check the link version in STATUS and ignore frame types it does not know.

Firmware 0.11 adds BOARD, GPS, MOTION and SPARE, sent only by a rev D board. The link version in
STATUS is unchanged: nothing a phone already reads has moved.
