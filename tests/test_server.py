"""Integration tests for AstroSyncConfig, CLI, HTTP REST API, and WebSocket control."""

from __future__ import annotations

import base64
import json
import os
import socket
import unittest
import urllib.error
import urllib.request

from astrosync.config import AstroSyncConfig
from astrosync.hardware.transports import VirtualTransport
from astrosync.server import AstroSyncController, AstroSyncServer, read_ws_frame


def _masked_client_text_frame(message: str) -> bytes:
    payload = message.encode("utf-8")
    mask = os.urandom(4)
    masked = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
    return bytes([0x81, 0x80 | len(payload)]) + mask + masked


class ServerAndConfigTests(unittest.TestCase):
    def test_config_validation_fails_fast(self) -> None:
        with self.assertRaisesRegex(ValueError, "fps"):
            AstroSyncConfig(fps=0)
        with self.assertRaisesRegex(ValueError, "power of two"):
            AstroSyncConfig(fft_size=500)
        with self.assertRaisesRegex(ValueError, "serial_port"):
            AstroSyncConfig(transport="serial")
        with self.assertRaisesRegex(ValueError, "tap_command"):
            AstroSyncConfig(audio_source="tap")

    def test_http_static_api_and_websocket_flow(self) -> None:
        fake_time = [0.0]
        transport = VirtualTransport()
        config = AstroSyncConfig(host="127.0.0.1", port=0, fps=30, laser_master_enabled=False)
        controller = AstroSyncController(
            config=config,
            transport=transport,
            clock=lambda: fake_time[0],
        )
        server = AstroSyncServer(controller)
        server.start_background()
        try:
            host, port = server.address
            base = f"http://{host}:{port}"

            # Serve frontend HTML, CSS, and JS.
            for path, expected_snippet in (
                ("/", "AstroSync"),
                ("/styles.css", "--laser"),
                ("/app.js", "toggleWebSerial"),
            ):
                with urllib.request.urlopen(f"{base}{path}", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn(expected_snippet, resp.read().decode("utf-8"))

            # Reject path traversal / unknown routes.
            with self.assertRaises(urllib.error.HTTPError) as not_found:
                urllib.request.urlopen(f"{base}/../pyproject.toml", timeout=3)
            self.assertEqual(not_found.exception.code, 404)
            not_found.exception.close()

            # Update mode and verify laser safety defaults off.
            req = urllib.request.Request(
                f"{base}/api/control",
                data=json.dumps({"mode": "solid", "projectorA": {"color": "#224466"}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(body["settings"]["mode"], "solid")
                self.assertFalse(body["settings"]["laserMasterEnabled"])

            # Invalid mode returns 400.
            bad_req = urllib.request.Request(
                f"{base}/api/control",
                data=json.dumps({"mode": "invalid-mode"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as bad_resp:
                urllib.request.urlopen(bad_req, timeout=3)
            self.assertEqual(bad_resp.exception.code, 400)
            bad_resp.exception.close()

            # Real RFC 6455 WebSocket handshake + control command round-trip.
            ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
            with socket.create_connection((host, port), timeout=3) as sock:
                handshake = (
                    f"GET /ws HTTP/1.1\r\n"
                    f"Host: {host}:{port}\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {ws_key}\r\n"
                    f"Sec-WebSocket-Version: 13\r\n\r\n"
                )
                sock.sendall(handshake.encode("ascii"))
                headers = sock.recv(4096)
                self.assertIn(b"101 Switching Protocols", headers)

                # Initial snapshot pushed immediately on connect.
                init_frame = read_ws_frame(sock)
                assert init_frame is not None
                self.assertEqual(init_frame[0], 0x1)
                init_data = json.loads(init_frame[1].decode("utf-8"))
                self.assertEqual(init_data["type"], "frame")

                # Send a control patch over WebSocket to arm laser master.
                sock.sendall(_masked_client_text_frame(json.dumps({"laserMasterEnabled": True})))
                updated_data = None
                for _ in range(5):
                    next_frame = read_ws_frame(sock)
                    if next_frame is None:
                        break
                    payload = json.loads(next_frame[1].decode("utf-8"))
                    if payload.get("settings", {}).get("laserMasterEnabled") is True:
                        updated_data = payload
                        break
                self.assertIsNotNone(updated_data)
                sock.sendall(bytes([0x88, 0x80]) + os.urandom(4))  # Close frame

            # Advance clock and ensure transport received frames.
            fake_time[0] += 0.2
            controller.step_once()
            self.assertGreater(transport.frames_sent, 0)
            self.assertIsNotNone(transport.last_frame)
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
