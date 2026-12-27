# Unlocking all 16 hardware PWM channels on micro:bit V2.21 (`nRF52833`)

Default MicroPython and MakeCode helpers expose **3 simultaneous hardware PWM pins** (`P0`, `P1`, `P2`), which is perfect for driving **Projector A's Red, Green, and Blue channels** right away with zero extra parts.

When you wire up **Projector B + both motors + both lasers** (up to 10 channels total), you do **not** need to buy another board—the `nRF52833` inside your micro:bit V2.21 actually includes **4 hardware PWM peripherals (`PWM0`, `PWM1`, `PWM2`, `PWM3`) with 4 channels each = 16 independent hardware PWM outputs**.

## Recommended mapping for dual projectors

Avoid pins wired to the internal LED matrix columns/rows unless you turn the display off. Safe external edge pins on micro:bit V2:

| Channel | Pin | PWM Module |
|---|---|---|
| Projector A Red | `P0` | `PWM0` ch0 |
| Projector A Green | `P1` | `PWM0` ch1 |
| Projector A Blue | `P2` | `PWM0` ch2 |
| Projector A Motor | `P8` | `PWM0` ch3 |
| Projector A Laser | `P12` | `PWM1` ch0 |
| Projector B Red | `P13` | `PWM1` ch1 |
| Projector B Green | `P14` | `PWM1` ch2 |
| Projector B Blue | `P15` | `PWM1` ch3 |
| Projector B Motor | `P16` | `PWM2` ch0 |
| Projector B Laser | `P9` | `PWM2` ch1 |

*(Double-check `P9` / `P12` availability on your exact V2.21 edge breakout; `P13/P14/P15` are also the SPI lines if you aren't using SPI.)*

## How to drive all 4 PWM peripherals

Use **Zephyr RTOS / nRF Connect SDK** or **CODAL C++** directly on the `nRF52833` (instead of MakeCode's 3-channel wrapper):

1. Configure `PWM0`, `PWM1`, and `PWM2` with a shared period (for example **4,000 µs = 250 Hz** for smooth LED dimming and quiet DC motor drive).
2. Load each module's 4-channel EasyDMA duty sequence directly from RAM whenever a valid CRC-8 `AS,...` serial line arrives over USB (`115200` baud).
3. Keep both laser pins initialized to `0` duty (and add physical 10 kΩ pull-downs on the MOSFET/transistor inputs) so lasers never flash during boot or reset.

> **Important:** The micro:bit's 5×5 LED matrix stays available while using those pins, so you can keep live audio spectrum bars running on the front of the board too.
