"""Command-line entry point for AstroSync."""

from __future__ import annotations

import argparse
import sys
import webbrowser
from collections.abc import Sequence

from astrosync.config import VALID_AUDIO_SOURCES, VALID_TRANSPORTS, AstroSyncConfig
from astrosync.hardware.transports import list_serial_ports
from astrosync.patterns.engine import AVAILABLE_MODES
from astrosync.server import AstroSyncController, AstroSyncServer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="astrosync",
        description="Audio-reactive dual galaxy projector controller for Mac + micro:bit V2 / ESP32.",
    )
    sub = parser.add_subparsers(dest="command")

    def _add_runtime_flags(cmd: argparse.ArgumentParser) -> None:
        cmd.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
        cmd.add_argument("--port", type=int, default=8765, help="Web UI port (default: 8765)")
        cmd.add_argument("--fps", type=int, default=60, help="Frame rate 1..120 (default: 60)")
        cmd.add_argument("--mode", choices=AVAILABLE_MODES, default="ncs", help="Starting mode")
        cmd.add_argument("--laser-on", action="store_true", help="Enable laser master safety on boot")
        cmd.add_argument("--open", action="store_true", dest="open_browser", help="Open browser UI")

    demo_cmd = sub.add_parser("demo", help="Launch live simulator with built-in 128 BPM synth audio")
    _add_runtime_flags(demo_cmd)

    run_cmd = sub.add_parser("run", help="Run controller against real audio and/or projector hardware")
    _add_runtime_flags(run_cmd)
    run_cmd.add_argument("--audio", choices=VALID_AUDIO_SOURCES, default="demo")
    run_cmd.add_argument("--audio-device", default=None, help="Input device name (e.g. 'BlackHole 2ch')")
    run_cmd.add_argument("--tap-cmd", default=None, help="Command outputting float32 mono PCM (e.g. macOS audio_tap)")
    run_cmd.add_argument("--transport", choices=VALID_TRANSPORTS, default="virtual")
    run_cmd.add_argument("--serial-port", default=None, help="USB serial device for micro:bit V2")
    run_cmd.add_argument("--baud", type=int, default=115200)
    run_cmd.add_argument("--udp-host", default="127.0.0.1")
    run_cmd.add_argument("--udp-port", type=int, default=7777)

    sub.add_parser("list-ports", help="List detected USB serial ports (micro:bit V2)")
    sub.add_parser("list-audio", help="List audio capture devices via sounddevice")
    return parser


def _config_from_args(args: argparse.Namespace) -> AstroSyncConfig:
    if args.command == "demo":
        return AstroSyncConfig(
            host=args.host,
            port=args.port,
            fps=args.fps,
            default_mode=args.mode,
            laser_master_enabled=args.laser_on,
            open_browser=args.open_browser,
            audio_source="demo",
            transport="virtual",
        )
    return AstroSyncConfig(
        host=args.host,
        port=args.port,
        fps=args.fps,
        default_mode=args.mode,
        laser_master_enabled=args.laser_on,
        open_browser=args.open_browser,
        audio_source=args.audio,
        audio_device=args.audio_device,
        tap_command=args.tap_cmd,
        transport=args.transport,
        serial_port=args.serial_port,
        serial_baud=args.baud,
        udp_host=args.udp_host,
        udp_port=args.udp_port,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command is None:
        args = parser.parse_args(["demo"])

    if args.command == "list-ports":
        ports = list_serial_ports()
        if not ports:
            print("No serial ports found (or pyserial not installed).")
            return 0
        for item in ports:
            print(f"{item['device']}  {item['description']}")
        return 0

    if args.command == "list-audio":
        try:
            import sounddevice as sd  # type: ignore[import-not-found]
        except ImportError:
            print("sounddevice is not installed. Run: pip install 'astrosync[audio]'", file=sys.stderr)
            return 1
        print(sd.query_devices())
        return 0

    try:
        config = _config_from_args(args)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    controller = AstroSyncController(config)
    server = AstroSyncServer(controller)
    host, port = server.address
    url = f"http://{host}:{port}"
    print(f"AstroSync running at {url}")
    print(f"  Audio source : {config.audio_source}")
    print(f"  Transport    : {config.transport}")
    print(f"  Laser master : {'ON' if config.laser_master_enabled else 'OFF (safe default)'}")
    print("Press Ctrl+C to stop.")
    if config.open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping AstroSync.")
    return 0
