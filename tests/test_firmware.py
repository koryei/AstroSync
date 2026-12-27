"""Interoperability tests confirming micro:bit V2 firmware parses host wire frames."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from astrosync.protocol import ProjectorState, SyncFrame, encode_serial_line

FIRMWARE_PATH = Path(__file__).resolve().parent.parent / "firmware" / "microbit_v2" / "main.py"


def _load_firmware_helpers() -> dict[str, object]:
    """Load pure helper functions (crc8, byte_to_pwm, parse_frame) without running the loop."""
    source = FIRMWARE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(FIRMWARE_PATH))
    helper_nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in {"crc8", "byte_to_pwm", "parse_frame"}
    ]
    module = ast.Module(body=helper_nodes, type_ignores=[])
    namespace: dict[str, object] = {}
    exec(compile(module, str(FIRMWARE_PATH), "exec"), namespace)
    return namespace


class FirmwareInteropTests(unittest.TestCase):
    def test_microbit_firmware_decodes_host_serial_frame(self) -> None:
        helpers = _load_firmware_helpers()
        parse_frame = helpers["parse_frame"]
        byte_to_pwm = helpers["byte_to_pwm"]

        frame = SyncFrame(
            sequence=19,
            projectors=(
                ProjectorState(red=255, green=127, blue=12, motor=90, laser=0),
                ProjectorState(red=10, green=20, blue=30, motor=40, laser=50),
            ),
        )
        line = encode_serial_line(frame)
        self.assertEqual(parse_frame(line), (255, 127, 12, 90, 0))  # type: ignore[operator]
        self.assertIsNone(parse_frame(line.replace("127", "128", 1)))  # type: ignore[operator]
        self.assertIsNone(parse_frame("NOISE,1,2,3\n"))  # type: ignore[operator]
        self.assertEqual(byte_to_pwm(0), 0)  # type: ignore[operator]
        self.assertEqual(byte_to_pwm(255), 1023)  # type: ignore[operator]


if __name__ == "__main__":
    unittest.main()
