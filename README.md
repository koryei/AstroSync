# AstroSync

Audio-reactive dual galaxy projector controller built for a **Mac + BBC micro:bit V2** (or optional ESP32) and modded **West & Arrow Galaxy Astronaut Projectors** (Target TCIN `90065306` / `WA-ML 120` family).

It replaces the limited stock IR remote with full RGB color mixing, variable nebula rotation, timed scene automations, a **live ceiling simulator in your browser**, and real-time **NCS-style music sync** that works even while listening on **AirPods**—with zero paid dependencies.

## Quick start (no hardware needed)

Requirements: **Python 3.11+**. The core studio server uses only Python's standard library.

```bash
git clone https://github.com/koryei/AstroSync.git
cd AstroSync
python3 -m astrosync demo --open
```

Your browser opens to `http://127.0.0.1:8765`, showing:
- A live dual-projector ceiling simulation (additive RGB nebula clouds + green 532 nm diffraction stars + optional NCS audio ring)
- A simulated **BBC micro:bit V2 5×5 LED matrix** showing live audio levels
- Real-time **CRC-8 serial wire frames** (`AS,...`) identical to what streams over USB
- Built-in **128 BPM browser synth beat**, **MP3/WAV file loader**, **mic mode**, and **Web Serial** USB connection for Chrome/Edge
- **Laser master safety** defaulting to **OFF** on every launch

## Putting the Python code onto your micro:bit V2

You have two easy browser editors—pick whichever you prefer:

1. **Official micro:bit Python Editor (recommended):**
   - Open [python.microbit.org](https://python.microbit.org).
   - Paste [firmware/microbit_v2/main.py](firmware/microbit_v2/main.py).
   - Plug in your **micro:bit V2** over USB and click **Send to micro:bit** (or download the `.hex` file and drag it onto the `MICROBIT` drive).
2. **Microsoft MakeCode (Python tab):**
   - Open [makecode.microbit.org](https://makecode.microbit.org) → **New Project** → switch from Blocks to **Python**.
   - Paste [firmware/microbit_v2/makecode_main.py](firmware/microbit_v2/makecode_main.py) and download to the micro:bit.

Once flashed:
- **Button A** toggles standalone rainbow glow mode (no Mac required).
- **Button B** toggles the 5×5 LED bar visualizer on or off.
- From Chrome/Edge in the AstroSync studio UI, click **Connect micro:bit USB** to stream directly over Web Serial—no extra Python packages needed.

## Real Mac music sync (works with AirPods and speakers)

The stock astronaut projector uses a tiny room microphone, so it misses quiet music and cannot hear AirPods at all. AstroSync reads your Mac's audio directly:

### Option A — Native macOS ScreenCaptureKit tap (no BlackHole)
Requires **macOS 13+** and Screen Recording permission for your terminal app:

```bash
swiftc -O macos/audio_tap.swift -o macos/audio_tap \
  -framework ScreenCaptureKit -framework CoreMedia -framework AVFoundation

pip install '.[serial]'
python3 -m astrosync list-ports
python3 -m astrosync run \
  --audio tap \
  --tap-cmd "./macos/audio_tap" \
  --transport serial \
  --serial-port /dev/cu.usbmodemXXXX \
  --open
```

### Option B — BlackHole / Loopback / Microphone
```bash
pip install '.[audio,serial]'
python3 -m astrosync list-audio
python3 -m astrosync run \
  --audio sounddevice \
  --audio-device "BlackHole 2ch" \
  --transport serial \
  --serial-port /dev/cu.usbmodemXXXX \
  --open
```

## Architecture

```mermaid
flowchart LR
    A["Mac audio (AirPods / Speakers / Demo)"] --> B["Pure-Python FFT analyzer (bass / mid / high / beat)"]
    B --> C["Pattern strategies & timed playlist"]
    C --> D["Laser master safety gate (defaults OFF)"]
    D --> E["HTTP + WebSocket studio UI (ceiling simulator + controls)"]
    D --> F["USB serial CRC-8 ASCII -> micro:bit V2 (nRF52833)"]
    D --> G["UDP CRC-8 binary -> ESP32 (optional Wi-Fi)"]
```

## Modes included

| Mode | Behavior |
|---|---|
| `ncs` | **NCS smooth:** sub-bass swells nebula brightness, mids drift hue gently, hi-hats spin the clouds |
| `ncs_drop` | **NCS overdrive:** near-dark pre-drop dips, 100% white-hot kick slams, hard palette flips per beat, and laser star bursts |
| `aurora` | Slow complementary cyan/violet/blue drifts nudged softly by the track |
| `breathe` | Smooth cosine fade lifted by bass kicks |
| `solid` | Exact manual hex RGB color, brightness, spin speed, and laser toggle per projector |
| `strobe` | Beat-locked magenta/cyan flashes with automatic fallback clock during silence |
| `split` | Projector A follows bass/kicks, Projector B follows melody/hi-hats independently |

Enable **Auto scene playlist** to cycle automatically through timed scenes.

## Hardware guide ($0 board-hijack + laser safety)

See [docs/HARDWARE_GUIDE.md](docs/HARDWARE_GUIDE.md) before opening your projector. It covers:
- Why you **only need a PH0/PH00 screwdriver** to get started if your PCB exposes separate transistors/MOSFETs
- How to keep the micro:bit V2's 3.3V / ~5 mA pins safe
- Unlocking all **16 hardware PWM channels** on your micro:bit V2.21 (`nRF52833`) for both projectors ([firmware/microbit_v2/nrf52_pwm_extension.md](firmware/microbit_v2/nrf52_pwm_extension.md))
- Wire protocol specification ([docs/PROTOCOL.md](docs/PROTOCOL.md))

## Optional wireless ESP32 expansion

If you later want wireless Wi-Fi control over both projectors without a USB cable, flash [firmware/esp32/astrosync_esp32.ino](firmware/esp32/astrosync_esp32.ino) to a **classic ESP32 DevKit** (16 LEDC channels; avoid ESP32-C3 for two full projectors) and run:

```bash
python3 -m astrosync run --transport udp --udp-host 192.168.1.50 --udp-port 7777
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
node --check astrosync/web/app.js
```

> **Verification note:** Automated tests, the studio server, and the micro:bit MicroPython frame parser interoperability tests were run and verified on Linux (Python 3.14). `macos/audio_tap.swift`, physical micro:bit V2 flashing, and ESP32 Arduino compilation require macOS / physical hardware.

## License

MIT
