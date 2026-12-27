"""Validated runtime configuration for AstroSync."""

from __future__ import annotations

from dataclasses import dataclass

VALID_TRANSPORTS = ("virtual", "serial", "udp")
VALID_AUDIO_SOURCES = ("demo", "sounddevice", "tap", "none")


@dataclass(slots=True)
class AstroSyncConfig:
    """Single config object so callers never juggle long positional argument lists.

    Every option is checked at construction time so invalid ports, rates, or
    transport names fail right away with a plain message.
    """

    host: str = "127.0.0.1"
    port: int = 8765
    fps: int = 60
    sample_rate: int = 44100
    fft_size: int = 1024
    transport: str = "virtual"
    serial_port: str | None = None
    serial_baud: int = 115200
    udp_host: str = "127.0.0.1"
    udp_port: int = 7777
    audio_source: str = "demo"
    audio_device: str | None = None
    tap_command: str | None = None
    default_mode: str = "ncs"
    laser_master_enabled: bool = False
    open_browser: bool = False

    def __post_init__(self) -> None:
        if not self.host:
            raise ValueError("host cannot be empty")
        if not (0 <= self.port <= 65535):
            raise ValueError(f"port must be between 0 and 65535, got {self.port}")
        if not (1 <= self.fps <= 120):
            raise ValueError(f"fps must be between 1 and 120, got {self.fps}")
        if not (8000 <= self.sample_rate <= 96000):
            raise ValueError(
                f"sample_rate must be between 8000 and 96000 Hz, got {self.sample_rate}"
            )
        if self.fft_size < 64 or (self.fft_size & (self.fft_size - 1)) != 0:
            raise ValueError(f"fft_size must be a power of two >= 64, got {self.fft_size}")
        if self.transport not in VALID_TRANSPORTS:
            raise ValueError(
                f"transport must be one of {VALID_TRANSPORTS}, got {self.transport!r}"
            )
        if self.audio_source not in VALID_AUDIO_SOURCES:
            raise ValueError(
                f"audio_source must be one of {VALID_AUDIO_SOURCES}, got {self.audio_source!r}"
            )
        if self.serial_baud < 9600:
            raise ValueError(f"serial_baud must be >= 9600, got {self.serial_baud}")
        if not (1 <= self.udp_port <= 65535):
            raise ValueError(f"udp_port must be between 1 and 65535, got {self.udp_port}")
        if self.transport == "serial" and not self.serial_port:
            raise ValueError("serial_port is required when transport='serial'")
        if self.audio_source == "tap" and not self.tap_command:
            raise ValueError("tap_command is required when audio_source='tap'")
