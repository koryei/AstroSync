"""Zero-dependency HTTP + WebSocket studio server and real-time frame scheduler.

Runs the 60 fps audio -> pattern -> hardware loop in a background thread and
broadcasts live telemetry to every connected browser tab so the simulated
ceiling and real micro:bit/ESP32 stay tightly synchronized.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import threading
import time
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from astrosync.audio.analyzer import AudioAnalyzer, AudioMetrics
from astrosync.audio.sources import AudioSource, create_audio_source
from astrosync.config import AstroSyncConfig
from astrosync.hardware.transports import OutputTransport, create_transport
from astrosync.patterns.automations import AutomationPlaylist, default_showcase_playlist
from astrosync.patterns.engine import (
    AVAILABLE_MODES,
    EngineSettings,
    PatternEngine,
    ProjectorOverride,
    hex_to_rgb,
)
from astrosync.protocol import SyncFrame, encode_serial_line

WEB_DIR = Path(__file__).parent / "web"
STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
WS_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def encode_ws_text_frame(message: str) -> bytes:
    """Wrap a UTF-8 text payload into an unmasked server-to-client WebSocket frame."""
    payload = message.encode("utf-8")
    length = len(payload)
    if length < 126:
        header = bytes([0x81, length])
    elif length < 65536:
        header = struct.pack("!BBH", 0x81, 126, length)
    else:
        header = struct.pack("!BBQ", 0x81, 127, length)
    return header + payload


def _recv_exact(sock: Any, size: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < size:
        chunk = sock.recv(size - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def read_ws_frame(sock: Any) -> tuple[int, bytes] | None:
    """Read one WebSocket frame from a client socket; returns None on disconnect."""
    header = _recv_exact(sock, 2)
    if header is None:
        return None
    opcode = header[0] & 0x0F
    masked = (header[1] & 0x80) != 0
    length = header[1] & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2)
        if ext is None:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = _recv_exact(sock, 8)
        if ext is None:
            return None
        length = struct.unpack("!Q", ext)[0]
    if length > 65536:
        return None
    mask = _recv_exact(sock, 4) if masked else b""
    if masked and mask is None:
        return None
    data = _recv_exact(sock, length)
    if data is None:
        return None
    if masked:
        assert mask is not None
        data = bytes(byte ^ mask[i % 4] for i, byte in enumerate(data))
    return opcode, data


def _update_projector(override: ProjectorOverride, payload: dict[str, Any]) -> None:
    if "color" in payload:
        if not isinstance(payload["color"], str):
            raise ValueError("projector color must be a '#RRGGBB' string")
        override.color = hex_to_rgb(payload["color"])
    if "brightness" in payload:
        val = float(payload["brightness"])
        if not (0.0 <= val <= 1.0):
            raise ValueError("brightness must be between 0.0 and 1.0")
        override.brightness = val
    if "motorSpeed" in payload:
        val = float(payload["motorSpeed"])
        if not (0.0 <= val <= 1.0):
            raise ValueError("motorSpeed must be between 0.0 and 1.0")
        override.motor_speed = val
    if "laserEnabled" in payload:
        if not isinstance(payload["laserEnabled"], bool):
            raise ValueError("laserEnabled must be a boolean")
        override.laser_enabled = payload["laserEnabled"]


class AstroSyncController:
    """Thread-safe state machine connecting audio analysis, patterns, and hardware output."""

    def __init__(
        self,
        config: AstroSyncConfig,
        audio_source: AudioSource | None = None,
        transport: OutputTransport | None = None,
        playlist: AutomationPlaylist | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.audio_source = audio_source or create_audio_source(config)
        self.transport = transport or create_transport(config)
        self.analyzer = AudioAnalyzer(sample_rate=config.sample_rate, fft_size=config.fft_size)
        self.engine = PatternEngine(initial_mode=config.default_mode)
        self.playlist = playlist or default_showcase_playlist()
        self.clock = clock

        self.settings = EngineSettings(
            mode=config.default_mode,
            laser_master_enabled=config.laser_master_enabled,
        )
        self._lock = threading.Lock()
        self._ws_clients: set[Any] = set()
        self._start_time = self.clock()
        self._last_frame = SyncFrame(
            sequence=0,
            projectors=(
                self.engine.render_frame(0.0, AudioMetrics(), self.settings).projectors
            ),
        )
        self._last_audio = AudioMetrics()
        self._active_step_index = 0
        self._active_step_label = self.playlist.steps[0].label
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def apply_control(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and apply a partial settings update from HTTP or WebSocket."""
        with self._lock:
            if "mode" in payload:
                mode = payload["mode"]
                if not isinstance(mode, str) or mode not in AVAILABLE_MODES:
                    raise ValueError(f"mode must be one of {AVAILABLE_MODES}")
                self.settings.mode = mode
                # Picking a mode manually hands control back from the timed playlist.
                if "automationEnabled" not in payload:
                    self.settings.automation_enabled = False
            if "audioReactivity" in payload:
                val = float(payload["audioReactivity"])
                if not (0.0 <= val <= 1.0):
                    raise ValueError("audioReactivity must be between 0.0 and 1.0")
                self.settings.audio_reactivity = val
            if "speed" in payload:
                val = float(payload["speed"])
                if not (0.1 <= val <= 3.0):
                    raise ValueError("speed must be between 0.1 and 3.0")
                self.settings.speed = val
            if "laserMasterEnabled" in payload:
                if not isinstance(payload["laserMasterEnabled"], bool):
                    raise ValueError("laserMasterEnabled must be a boolean")
                self.settings.laser_master_enabled = payload["laserMasterEnabled"]
            if "automationEnabled" in payload:
                if not isinstance(payload["automationEnabled"], bool):
                    raise ValueError("automationEnabled must be a boolean")
                self.settings.automation_enabled = payload["automationEnabled"]
            if "projectorA" in payload:
                if not isinstance(payload["projectorA"], dict):
                    raise ValueError("projectorA must be an object")
                _update_projector(self.settings.projector_a, payload["projectorA"])
            if "projectorB" in payload:
                if not isinstance(payload["projectorB"], dict):
                    raise ValueError("projectorB must be an object")
                _update_projector(self.settings.projector_b, payload["projectorB"])
            return self.snapshot()

    def step_once(self) -> dict[str, Any]:
        """Advance one simulation/output frame and return its JSON-ready snapshot."""
        now_s = self.clock()
        elapsed_s = max(0.0, now_s - self._start_time)
        samples_per_tick = max(self.config.fft_size, self.config.sample_rate // self.config.fps)
        samples = self.audio_source.read_samples(samples_per_tick)
        audio = self.analyzer.analyze(samples, elapsed_s)

        with self._lock:
            if self.settings.automation_enabled:
                idx, step = self.playlist.apply(elapsed_s, self.settings)
                self._active_step_index = idx
                self._active_step_label = step.label
            frame = self.engine.render_frame(elapsed_s, audio, self.settings)
            self._last_audio = audio
            self._last_frame = frame
            snap = self.snapshot()

        self.transport.send(frame)
        return snap

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of settings, audio, and projector outputs."""
        return {
            "type": "frame",
            "seq": self._last_frame.sequence,
            "serialLine": encode_serial_line(self._last_frame).strip(),
            "transport": self.transport.name,
            "audioSource": self.audio_source.name,
            "settings": self.settings.as_dict(),
            "audio": self._last_audio.as_dict(),
            "automation": {
                "enabled": self.settings.automation_enabled,
                "activeIndex": self._active_step_index,
                "activeLabel": self._active_step_label,
                "steps": self.playlist.as_list(),
            },
            "projectors": [proj.as_dict() for proj in self._last_frame.projectors],
            "modes": list(AVAILABLE_MODES),
        }

    def add_ws_client(self, sock: Any) -> None:
        with self._lock:
            self._ws_clients.add(sock)

    def remove_ws_client(self, sock: Any) -> None:
        with self._lock:
            self._ws_clients.discard(sock)

    def broadcast(self, message: str) -> None:
        frame = encode_ws_text_frame(message)
        dead: list[Any] = []
        with self._lock:
            clients = list(self._ws_clients)
        for sock in clients:
            try:
                sock.sendall(frame)
            except OSError:
                dead.append(sock)
        for sock in dead:
            self.remove_ws_client(sock)

    def start_loop(self) -> None:
        self.audio_source.start()
        self.transport.open()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        frame_interval = 1.0 / self.config.fps
        while not self._stop_event.is_set():
            tick_start = time.monotonic()
            snap = self.step_once()
            self.broadcast(json.dumps(snap, separators=(",", ":")))
            sleep_for = frame_interval - (time.monotonic() - tick_start)
            if sleep_for > 0:
                self._stop_event.wait(sleep_for)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.audio_source.close()
        self.transport.close()


def _make_handler(controller: AstroSyncController) -> type[BaseHTTPRequestHandler]:
    class AstroSyncHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/ws":
                self._handle_websocket()
                return
            if path == "/api/state":
                self._send_json(HTTPStatus.OK, controller.snapshot())
                return
            if path == "/api/modes":
                self._send_json(HTTPStatus.OK, {"modes": list(AVAILABLE_MODES)})
                return
            if path in STATIC_FILES:
                filename, content_type = STATIC_FILES[path]
                file_path = WEB_DIR / filename
                content = file_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown path: {path}"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path != "/api/control":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
                return
            length_raw = self.headers.get("Content-Length", "0")
            try:
                length = int(length_raw)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return
            if length <= 0 or length > 16384:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Payload size out of range"})
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                snap = controller.apply_control(payload)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, snap)

        def _handle_websocket(self) -> None:
            ws_key = self.headers.get("Sec-WebSocket-Key")
            if not ws_key:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing Sec-WebSocket-Key"})
                return
            accept_raw = hashlib.sha1((ws_key + WS_MAGIC_GUID).encode("ascii")).digest()
            accept_val = base64.b64encode(accept_raw).decode("ascii")
            self.send_response(HTTPStatus.SWITCHING_PROTOCOLS, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_val)
            self.end_headers()

            sock = self.connection
            controller.add_ws_client(sock)
            try:
                sock.sendall(encode_ws_text_frame(json.dumps(controller.snapshot())))
                while True:
                    frame = read_ws_frame(sock)
                    if frame is None:
                        break
                    opcode, data = frame
                    if opcode == 0x8:  # Close frame
                        break
                    if opcode == 0x9:  # Ping -> reply with Pong
                        sock.sendall(bytes([0x8A, len(data)]) + data)
                        continue
                    if opcode == 0x1:  # Text JSON control command
                        try:
                            payload = json.loads(data.decode("utf-8"))
                            if isinstance(payload, dict):
                                snap = controller.apply_control(payload)
                                controller.broadcast(json.dumps(snap, separators=(",", ":")))
                        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                            err = json.dumps({"type": "error", "error": str(exc)})
                            sock.sendall(encode_ws_text_frame(err))
            except OSError:
                pass
            finally:
                controller.remove_ws_client(sock)

    return AstroSyncHandler


class AstroSyncServer:
    """Pairs an AstroSyncController with its HTTP + WebSocket server."""

    def __init__(self, controller: AstroSyncController) -> None:
        self.controller = controller
        self.httpd = ThreadingHTTPServer(
            (controller.config.host, controller.config.port),
            _make_handler(controller),
        )
        self.httpd.daemon_threads = True
        self._server_thread: threading.Thread | None = None

    @property
    def address(self) -> tuple[str, int]:
        host, port = self.httpd.server_address[:2]
        return str(host), int(port)

    def start_background(self) -> None:
        self.controller.start_loop()
        self._server_thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._server_thread.start()

    def serve_forever(self) -> None:
        self.controller.start_loop()
        try:
            self.httpd.serve_forever()
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self.controller.stop()
        self.httpd.shutdown()
        self.httpd.server_close()
