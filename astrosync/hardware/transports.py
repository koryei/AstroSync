"""Output transport adapters so the engine stays decoupled from physical hardware."""

from __future__ import annotations

import socket
from abc import ABC, abstractmethod

from astrosync.config import AstroSyncConfig
from astrosync.protocol import SyncFrame, encode_binary_frame, encode_serial_line


class OutputTransport(ABC):
    """Uniform interface that receives one SyncFrame per tick."""

    name: str

    def open(self) -> None:
        """Open ports or sockets before streaming starts."""

    @abstractmethod
    def send(self, frame: SyncFrame) -> None:
        """Deliver one frame to the target device."""

    def close(self) -> None:
        """Release hardware resources cleanly."""


class VirtualTransport(OutputTransport):
    """In-memory sink used when previewing in the browser simulator or running tests."""

    name = "virtual"

    def __init__(self) -> None:
        self.last_frame: SyncFrame | None = None
        self.frames_sent = 0

    def send(self, frame: SyncFrame) -> None:
        self.last_frame = frame
        self.frames_sent += 1


class MicroBitSerialTransport(OutputTransport):
    """Streams CRC-8 ASCII lines over USB serial to a BBC micro:bit V2."""

    name = "serial"

    def __init__(self, port: str, baudrate: int = 115200) -> None:
        self.port = port
        self.baudrate = baudrate
        self._serial: object | None = None

    def open(self) -> None:
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "pyserial is not installed. Run: pip install 'astrosync[serial]'"
            ) from exc
        self._serial = serial.Serial(self.port, self.baudrate, timeout=0.05, write_timeout=0.05)

    def send(self, frame: SyncFrame) -> None:
        if self._serial is None:
            raise RuntimeError("Serial transport is not open")
        payload = encode_serial_line(frame).encode("ascii")
        self._serial.write(payload)  # type: ignore[attr-defined]

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()  # type: ignore[attr-defined]
            self._serial = None


class UdpTransport(OutputTransport):
    """Streams compact binary CRC-8 frames over Wi-Fi UDP to an ESP32."""

    name = "udp"

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None

    def open(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, frame: SyncFrame) -> None:
        if self._sock is None:
            raise RuntimeError("UDP transport is not open")
        self._sock.sendto(encode_binary_frame(frame), (self.host, self.port))

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


def list_serial_ports() -> list[dict[str, str]]:
    """List detected serial devices without crashing when pyserial is absent."""
    try:
        from serial.tools import list_ports  # type: ignore[import-not-found]
    except ImportError:
        return []
    return [
        {"device": port.device, "description": port.description or ""}
        for port in list_ports.comports()
    ]


def create_transport(config: AstroSyncConfig) -> OutputTransport:
    """Factory selecting the output transport adapter from config."""
    if config.transport == "serial":
        assert config.serial_port is not None
        return MicroBitSerialTransport(port=config.serial_port, baudrate=config.serial_baud)
    if config.transport == "udp":
        return UdpTransport(host=config.udp_host, port=config.udp_port)
    return VirtualTransport()
