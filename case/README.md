# Daughter box: printed case

A tray, a lid and a small plug for the programming header, for the rev B board.
132 x 55 x 21.5 mm outside, about 48 g of ASA. **Modelled and checked for collisions; not yet
printed.** Treat the first print as a test piece.

| File | Part | Size | Prints |
|---|---|---|---|
| `16M-Box-case-base.stl` | Tray | 132 x 55 x 18.5 mm | floor down |
| `16M-Box-case-lid.stl` | Lid | 132 x 55 x 14.5 mm | top down |
| `16M-Box-case-plug.stl` | J5 plug | 22 x 7.6 x 4.2 mm | flange down |

The STLs are already turned to those faces. None needs supports.

## Printing

- **ASA** (or ABS). PETG and PLA go soft under a 916's seat. PETG is fine for a fit test.
- 0.2 mm layers, 0.4 mm nozzle or smaller (the terminal labels are 0.4 mm lines), 3 walls,
  25 % infill or more.
- Brim on the base and lid, part cooling fan off or very low, enclosed printer.
- **Print the base first and try the board in it** before printing the rest.

## What you need besides the prints

- 2 x M3 heat-set inserts, about 4.6 mm across the knurl and 5.7 mm long (the holes are 4.0 mm)
- 2 x M3 x 8 button-head screws
- Cable ties up to 5 mm wide, or 3M Dual Lock for the flat underside

## How it goes together

- The board rests on ledges under its bare long edges, 3 mm off the floor, antenna toward the
  end with no screws. Six posts in the lid press it down; two stops keep it from sliding toward
  the wires.
- The 12 terminal names are raised on the floor beside the terminals.
- Each lead lies in its own notch in the end wall: four wideband wires, three bike wires, two AiM
  wires, one 12 V wire, in the same order as the terminals. Teeth on the lid pinch each lead by
  about 0.3 mm, so a tug on a lead does not reach the terminal screws. The notches are sized for
  1.8 mm wire (20 AWG silicone or TXL).
- The lid's tongue hooks under the antenna-end wall, then the cable end swings down and two
  screws hold it. No metal near the antenna.
- Lid openings: a poke hole over BOOT, a 3 mm hole over the LED, and the snap plug over J5.
- A drain hole goes through the cable-end wall at floor level. Mount the box with the cables
  pointing down.

## What is not known yet

- Board thickness and part heights are from the KiCad footprints, not a measured board. The lid
  posts and comb may need a small change after a first print.
- The press of the inserts and the snap of the plug are sized by hand.
- The LED and BOOT holes are open: splash-resistant, not sealed.

`source/` holds the model the STLs were exported from (Partdown text, from Claude's 3D Builds).
The main sizes are parameters at the top of `base.part`.
