# AstroSync MakeCode Python firmware for BBC micro:bit V2
# Paste into https://makecode.microbit.org -> New Project -> switch to Python tab.
#
# Pin mapping (Projector A RGB):
#   P0 -> Red driver input   | P1 -> Green driver input | P2 -> Blue driver input
#   GND -> Shared ground with projector 5V supply
#
# Button A toggles standalone rainbow mode. Button B toggles the 5x5 bar display.

serial.redirect_to_usb()
serial.set_baud_rate(BaudRate.BAUD_RATE115200)

pins.analog_set_period(AnalogPin.P0, 4000)
pins.analog_set_period(AnalogPin.P1, 4000)
pins.analog_set_period(AnalogPin.P2, 4000)
pins.analog_write_pin(AnalogPin.P0, 0)
pins.analog_write_pin(AnalogPin.P1, 0)
pins.analog_write_pin(AnalogPin.P2, 0)

standalone = False
show_matrix = True
last_frame_ms = -5000


def crc8(text: str) -> int:
    crc = 0
    for i in range(len(text)):
        crc = crc ^ text.char_code_at(i)
        for _ in range(8):
            if (crc & 0x80) != 0:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def byte_to_pwm(value: int) -> int:
    if value <= 0:
        return 0
    if value >= 255:
        return 1023
    return Math.idiv(value * 1023, 255)


def apply_rgb(r: int, g: int, b: int):
    pins.analog_write_pin(AnalogPin.P0, byte_to_pwm(r))
    pins.analog_write_pin(AnalogPin.P1, byte_to_pwm(g))
    pins.analog_write_pin(AnalogPin.P2, byte_to_pwm(b))


def draw_bars(r: int, g: int, b: int, motor: int, laser: int):
    if not show_matrix:
        basic.clear_screen()
        return
    levels = [r, g, b, motor, laser]
    for col in range(5):
        val = levels[col]
        height = Math.idiv(val * 5, 255)
        if val > 18 and height == 0:
            height = 1
        for row in range(5):
            if 5 - row <= height:
                led.plot(col, row)
            else:
                led.unplot(col, row)


def on_line():
    global standalone, last_frame_ms
    line = serial.read_line().trim()
    if len(line) < 10 or line.substr(0, 3) != "AS,":
        return
    parts = line.split(",")
    if len(parts) < 8:
        return
    checksum_hex = parts[len(parts) - 1]
    if len(checksum_hex) != 2:
        return
    body = line.substr(0, len(line) - 3)
    expected = crc8(body)
    got = parse_int(checksum_hex, 16)
    if got != expected:
        return
    r = parse_int(parts[2], 10)
    g = parse_int(parts[3], 10)
    b = parse_int(parts[4], 10)
    motor = parse_int(parts[5], 10)
    laser = parse_int(parts[6], 10)
    standalone = False
    last_frame_ms = input.running_time()
    apply_rgb(r, g, b)
    draw_bars(r, g, b, motor, laser)


def on_button_a():
    global standalone
    standalone = not standalone


def on_button_b():
    global show_matrix
    show_matrix = not show_matrix
    if not show_matrix:
        basic.clear_screen()


serial.on_data_received(serial.delimiters(Delimiters.NEW_LINE), on_line)
input.on_button_pressed(Button.A, on_button_a)
input.on_button_pressed(Button.B, on_button_b)


def on_forever():
    now = input.running_time()
    if standalone:
        pos = Math.idiv(now, 18) % 256
        if pos < 85:
            r, g, b = 255 - pos * 3, pos * 3, 0
        elif pos < 170:
            p = pos - 85
            r, g, b = 0, 255 - p * 3, p * 3
        else:
            p = pos - 170
            r, g, b = p * 3, 0, 255 - p * 3
        apply_rgb(r, g, b)
        draw_bars(r, g, b, 128, 0)
    elif now - last_frame_ms > 2000:
        basic.clear_screen()
        led.plot(2, 2)
    basic.pause(25)


basic.forever(on_forever)
