"""AstroSync MicroPython firmware for BBC micro:bit V2 (python.microbit.org).

Paste this file into https://python.microbit.org, connect your micro:bit V2
over USB, and click "Send to micro:bit" (or Download .hex and drag it on).

Pin mapping (Projector A RGB):
  - P0 -> Projector A Red transistor/MOSFET input
  - P1 -> Projector A Green transistor/MOSFET input
  - P2 -> Projector A Blue transistor/MOSFET input
  - GND -> Shared ground with the projector's 5V supply

Safety note: NEVER wire projector LEDs, motor, or laser directly to micro:bit
pins. Route signals through the projector's own driver transistors or external
logic-level N-channel MOSFETs.

Controls on the micro:bit itself:
  - Button A: toggle standalone rainbow demo mode (works without a Mac)
  - Button B: toggle the 5x5 LED bar visualizer on/off
"""

from microbit import button_a, button_b, display, pin0, pin1, pin2, running_time, sleep, uart

# Keep outputs safely off during startup before any host frames arrive.
pin0.set_analog_period(4)  # 250 Hz PWM avoids flicker on camera and to the eye
pin1.set_analog_period(4)
pin2.set_analog_period(4)
pin0.write_analog(0)
pin1.write_analog(0)
pin2.write_analog(0)

# Leaving tx/rx omitted keeps UART routed over the built-in USB cable.
uart.init(baudrate=115200)

standalone = False
show_matrix = True
last_frame_ms = -5000
rx_buffer = ""


def crc8(text):
    crc = 0
    for ch in text:
        crc ^= ord(ch)
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def byte_to_pwm(value):
    if value <= 0:
        return 0
    if value >= 255:
        return 1023
    return int(value * 1023 // 255)


def apply_rgb(r, g, b):
    pin0.write_analog(byte_to_pwm(r))
    pin1.write_analog(byte_to_pwm(g))
    pin2.write_analog(byte_to_pwm(b))


def draw_matrix(r, g, b, motor, laser):
    if not show_matrix:
        display.clear()
        return
    levels = (r, g, b, motor, laser)
    for col in range(5):
        height = int(levels[col] * 5 // 255)
        if levels[col] > 18 and height == 0:
            height = 1
        for row in range(5):
            brightness = 9 if (5 - row <= height) else 0
            display.set_pixel(col, row, brightness)


def parse_frame(line):
    line = line.strip()
    if not line.startswith("AS,"):
        return None
    parts = line.split(",")
    if len(parts) < 8:
        return None
    try:
        checksum_hex = parts[-1]
        if len(checksum_hex) != 2:
            return None
        received_crc = int(checksum_hex, 16)
        body = ",".join(parts[:-1])
        if received_crc != crc8(body):
            return None
        # Projector A channels sit right after "AS,<seq>".
        r = int(parts[2])
        g = int(parts[3])
        b = int(parts[4])
        motor = int(parts[5])
        laser = int(parts[6])
        return (r, g, b, motor, laser)
    except ValueError:
        return None


def rainbow_color(step):
    pos = step % 256
    if pos < 85:
        return (255 - pos * 3, pos * 3, 0)
    if pos < 170:
        pos -= 85
        return (0, 255 - pos * 3, pos * 3)
    pos -= 170
    return (pos * 3, 0, 255 - pos * 3)


while True:
    now = running_time()

    if button_a.was_pressed():
        standalone = not standalone
    if button_b.was_pressed():
        show_matrix = not show_matrix
        if not show_matrix:
            display.clear()

    if uart.any():
        chunk = uart.read()
        if chunk:
            try:
                rx_buffer += chunk.decode("ascii")
            except UnicodeError:
                rx_buffer = ""
            while "\n" in rx_buffer:
                line, rx_buffer = rx_buffer.split("\n", 1)
                parsed = parse_frame(line)
                if parsed is not None:
                    r, g, b, motor, laser = parsed
                    standalone = False
                    last_frame_ms = now
                    apply_rgb(r, g, b)
                    draw_matrix(r, g, b, motor, laser)
            if len(rx_buffer) > 256:
                rx_buffer = ""

    # Show gentle rainbow demo if toggled on or waiting with no Mac stream.
    if standalone:
        r, g, b = rainbow_color(now // 18)
        apply_rgb(r, g, b)
        draw_matrix(r, g, b, 128, 0)
        sleep(20)
    elif now - last_frame_ms > 2000:
        # Subtle breathing indicator on the center LED while waiting for USB frames.
        pulse = (now // 120) % 10
        level = pulse if pulse <= 5 else 10 - pulse
        if show_matrix:
            display.clear()
            display.set_pixel(2, 2, level + 2)
        sleep(20)
    else:
        sleep(4)
