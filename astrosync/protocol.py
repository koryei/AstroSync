"""Wire protocol for sending projector frames to a micro:bit V2 or ESP32.

We support two matching formats that carry the exact same data:
1. Checksummed ASCII lines (`AS,<seq>,<r0>,<g0>,<b0>,<m0>,<l0>,...,<crc>\\n`)
   for USB serial and Web Serial. Plain text is easy to read in a serial
   monitor and never gets mangled by MicroPython's text-mode stdin reader.
2. Compact binary packets (`0xAA 0x55 <ver> <seq> <count> <5 bytes each> <crc8>`)
   for low-overhead Wi-Fi UDP streaming to an ESP32.

Both formats end with a CRC-8 checksum so electrical noise or a partial cable
disconnect gets ignored instead of flashing the laser or scrambling colors.
"""

from __future__ import annotations

from dataclasses import dataclass

SYNC_BYTE_1 = 0xAA
SYNC_BYTE_2 = 0x55
PROTOCOL_VERSION = 0x01
ASCII_PREFIX = "AS"
CHANNELS_PER_PROJECTOR = 5


def clamp_byte(value: int | float) -> int:
    """Clamp any numeric level into the standard 0-255 PWM byte range."""
    if value < 0:
        return 0
    if value > 255:
        return 255
    return int(round(value))


def crc8(data: bytes) -> int:
    """Compute a standard CRC-8 (polynomial 0x07) over a byte sequence."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


@dataclass(frozen=True, slots=True)
class ProjectorState:
    """Output levels for one galaxy projector (each channel is 0-255)."""

    red: int = 0
    green: int = 0
    blue: int = 0
    motor: int = 0
    laser: int = 0

    def __post_init__(self) -> None:
        for field_name in ("red", "green", "blue", "motor", "laser"):
            val = getattr(self, field_name)
            if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= 255):
                raise ValueError(f"{field_name} must be an int in 0..255, got {val!r}")

    def as_tuple(self) -> tuple[int, int, int, int, int]:
        return (self.red, self.green, self.blue, self.motor, self.laser)

    def as_dict(self) -> dict[str, int]:
        return {
            "r": self.red,
            "g": self.green,
            "b": self.blue,
            "motor": self.motor,
            "laser": self.laser,
        }

    def with_laser_disabled(self) -> ProjectorState:
        """Return a copy with the laser safely forced to zero."""
        if self.laser == 0:
            return self
        return ProjectorState(self.red, self.green, self.blue, self.motor, 0)


@dataclass(frozen=True, slots=True)
class SyncFrame:
    """One synchronized lighting frame covering one or more projectors."""

    sequence: int
    projectors: tuple[ProjectorState, ...]

    def __post_init__(self) -> None:
        if not (0 <= self.sequence <= 255):
            raise ValueError(f"sequence must be in 0..255, got {self.sequence}")
        if not (1 <= len(self.projectors) <= 8):
            raise ValueError(f"projectors count must be in 1..8, got {len(self.projectors)}")

    def enforce_laser_safety(self, laser_master_enabled: bool) -> SyncFrame:
        """Force every projector's laser to 0 when the master safety switch is off."""
        if laser_master_enabled:
            return self
        return SyncFrame(
            sequence=self.sequence,
            projectors=tuple(proj.with_laser_disabled() for proj in self.projectors),
        )


def encode_serial_line(frame: SyncFrame) -> str:
    """Encode a SyncFrame into a CRC-8-protected ASCII line ending with newline."""
    fields: list[str] = [ASCII_PREFIX, str(frame.sequence)]
    for proj in frame.projectors:
        fields.extend(str(channel) for channel in proj.as_tuple())
    body = ",".join(fields)
    checksum = crc8(body.encode("ascii"))
    return f"{body},{checksum:02X}\n"


def decode_serial_line(line: str) -> SyncFrame:
    """Decode and validate an ASCII serial frame line."""
    stripped = line.strip()
    if not stripped:
        raise ValueError("empty frame line")
    parts = stripped.split(",")
    if len(parts) < 3 + CHANNELS_PER_PROJECTOR:
        raise ValueError(f"frame too short: {stripped!r}")
    if parts[0] != ASCII_PREFIX:
        raise ValueError(f"invalid prefix {parts[0]!r}, expected {ASCII_PREFIX!r}")

    body, checksum_hex = stripped.rsplit(",", 1)
    if len(checksum_hex) != 2:
        raise ValueError(f"invalid checksum format: {checksum_hex!r}")
    try:
        received_crc = int(checksum_hex, 16)
    except ValueError as exc:
        raise ValueError(f"non-hex checksum: {checksum_hex!r}") from exc

    expected_crc = crc8(body.encode("ascii"))
    if received_crc != expected_crc:
        raise ValueError(f"CRC mismatch: got {received_crc:02X}, expected {expected_crc:02X}")

    try:
        sequence = int(parts[1])
        channel_values = [int(item) for item in parts[2:-1]]
    except ValueError as exc:
        raise ValueError(f"non-integer field in frame: {stripped!r}") from exc

    if len(channel_values) % CHANNELS_PER_PROJECTOR != 0:
        raise ValueError(
            f"channel count {len(channel_values)} is not a multiple of {CHANNELS_PER_PROJECTOR}"
        )

    projectors = tuple(
        ProjectorState(*channel_values[i : i + CHANNELS_PER_PROJECTOR])
        for i in range(0, len(channel_values), CHANNELS_PER_PROJECTOR)
    )
    return SyncFrame(sequence=sequence, projectors=projectors)


def encode_binary_frame(frame: SyncFrame) -> bytes:
    """Encode a SyncFrame into a compact binary UDP packet."""
    header = bytes([SYNC_BYTE_1, SYNC_BYTE_2, PROTOCOL_VERSION, frame.sequence, len(frame.projectors)])
    payload = bytearray()
    for proj in frame.projectors:
        payload.extend(proj.as_tuple())
    packet_body = header + bytes(payload)
    return packet_body + bytes([crc8(packet_body)])


def decode_binary_frame(packet: bytes) -> SyncFrame:
    """Decode and validate a binary UDP SyncFrame packet."""
    min_length = 5 + CHANNELS_PER_PROJECTOR + 1
    if len(packet) < min_length:
        raise ValueError(f"packet too short: {len(packet)} bytes")
    if packet[0] != SYNC_BYTE_1 or packet[1] != SYNC_BYTE_2:
        raise ValueError("invalid sync bytes")
    if packet[2] != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version {packet[2]}")

    sequence = packet[3]
    count = packet[4]
    expected_len = 5 + (count * CHANNELS_PER_PROJECTOR) + 1
    if count < 1 or len(packet) != expected_len:
        raise ValueError(f"packet length {len(packet)} does not match {count} projectors")

    body = packet[:-1]
    received_crc = packet[-1]
    expected_crc = crc8(body)
    if received_crc != expected_crc:
        raise ValueError(f"CRC mismatch: got {received_crc:02X}, expected {expected_crc:02X}")

    projectors = tuple(
        ProjectorState(*packet[5 + i : 5 + i + CHANNELS_PER_PROJECTOR])
        for i in range(0, count * CHANNELS_PER_PROJECTOR, CHANNELS_PER_PROJECTOR)
    )
    return SyncFrame(sequence=sequence, projectors=projectors)
