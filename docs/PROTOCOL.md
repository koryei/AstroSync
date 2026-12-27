# AstroSync Wire Protocol (v1)

Every frame carries one or more projectors with **5 unsigned 8-bit channels** (`0–255`):

1. `red` — nebula LED red PWM duty cycle
2. `green` — nebula LED green PWM duty cycle
3. `blue` — nebula LED blue PWM duty cycle
4. `motor` — rotation disc DC motor PWM duty cycle
5. `laser` — green 532 nm star laser PWM duty cycle (forced to `0` when Laser Master is OFF)

Both formats use **CRC-8** (polynomial `0x07`, initial value `0x00`) so noisy cables or dropped packets never cause random colors or unexpected laser flashes.

## 1. ASCII serial format (micro:bit V2 USB / Web Serial)

```text
AS,<seq>,<r0>,<g0>,<b0>,<m0>,<l0>,<r1>,<g1>,<b1>,<m1>,<l1>,<CRC8_HEX>\n
```

Example:

```text
AS,42,255,64,12,180,200,0,220,255,95,128,14\n
```

- Baud rate: **115200**
- CRC-8 is computed over the ASCII bytes **before** the final comma and checksum (e.g., `AS,42,...,128`).
- At 60 fps (~46 bytes/frame = ~2,760 bytes/s), traffic uses under **25%** of 115200 baud bandwidth.

## 2. Binary UDP format (ESP32 Wi-Fi)

| Offset | Length | Field |
|---|---|---|
| `0` | 2 bytes | Sync header (`0xAA`, `0x55`) |
| `2` | 1 byte | Protocol version (`0x01`) |
| `3` | 1 byte | Sequence number (`0–255`) |
| `4` | 1 byte | Projector count `N` (`1–8`) |
| `5` | `5 × N` bytes | `[r, g, b, motor, laser]` per projector |
| `5 + 5N` | 1 byte | CRC-8 over bytes `0 .. (5 + 5N - 1)` |
