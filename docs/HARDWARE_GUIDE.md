# Hardware Guide — West & Arrow Astronaut Projector + micro:bit V2

This guide explains how to inspect and safely hijack a USB 5V 1A astronaut galaxy projector (such as the **West & Arrow Galaxy Astronaut Projector White**, Target TCIN `90065306` / `WA-ML 120` family) using a **BBC micro:bit V2.21** you already own.

## Before you open anything (safety first)

1. **Unplug USB power** before removing screws or touching the circuit board.
2. **Cover the green laser lens** with painter's tape or cardboard while testing. Never look directly into the beam, especially with the diffraction lens removed.
3. **Use a spare 5V wall charger** (not your Mac's USB port) while probing wires, so an accidental short cannot trip your laptop port.
4. **Never wire projector LEDs, motor, or laser straight to micro:bit pins.** micro:bit GPIO pins are **3.3V and ~5 mA max**—too weak to power the LEDs or motor directly. Always go through transistors or MOSFETs.

## Tools needed

- **PH0 / PH00 precision Phillips screwdriver** (do not pry screws with knives or scissors).
- Optional: a borrowed soldering iron and thin wire (alligator clips are too chunky for tiny SMD pins).

## The $0 board-hijack check

Open the shell carefully (watch for thin wires linking buttons/head to the main PCB) and photograph **both sides of the PCB** clearly.

Most 5V astronaut projectors contain:
- A **5V USB power jack** and current-limiting resistors for the RGB LED and green laser
- A small **DC motor** turning a textured disc behind the lens
- A small **control chip** (often SOP-8 / SOP-16) switching **separate tiny 3-pin transistors or MOSFETs** (commonly SOT-23 parts marked like `S8050`, `SS8050`, `2300`, or `AO3400`)

### Case 1: Separate transistors/MOSFETs on the PCB ($0 extra parts)
- Trace the three RGB control lines from the stock chip to the transistor inputs (base resistor or MOSFET gate).
- Isolate only those three stock chip outputs (so the stock chip cannot fight your micro:bit).
- Connect your micro:bit V2:
  - `P0` → Red transistor input
  - `P1` → Green transistor input
  - `P2` → Blue transistor input
  - `GND` → Projector PCB ground (**required**—all signals need a shared reference)
- If the transistor is a BJT (e.g., `S8050`), confirm its base resistor is **≥ 680 Ω** so current from the 3.3V pin stays safely below 5 mA (`(3.3 − 0.7) / 680 ≈ 3.8 mA`).

### Case 2: All-in-one blob / direct-drive chip (needs tiny external MOSFETs)
If there are no external transistors driving R, G, and B, buy logic-level N-channel MOSFETs (`IRLZ44N` or `FQP30N06L`, 5 per projector) + `10 kΩ` gate pull-down resistors + `1N4007` or `1N5819` flyback diodes for the DC motors, keeping the existing LED/laser current-limiting resistors in series.

## Reality check on "ceiling chess"

The astronaut projector's green laser shines through a **static plastic diffraction grating** that splits one beam into a fixed grid of dots—there are no moving mirrors, so it cannot draw text, shapes, or a chessboard. For playable ceiling chess paired with ambient room lighting, add a budget **LED mini video projector** connected to your Mac via HDMI/AirPlay later.
