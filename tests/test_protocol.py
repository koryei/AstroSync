"""Tests for the AstroSync CRC-8 ASCII and binary wire protocols."""

from __future__ import annotations

import unittest

from astrosync.protocol import (
    ProjectorState,
    SyncFrame,
    decode_binary_frame,
    decode_serial_line,
    encode_binary_frame,
    encode_serial_line,
)


class ProtocolTests(unittest.TestCase):
    def test_serial_ascii_round_trip_dual_projector(self) -> None:
        frame = SyncFrame(
            sequence=42,
            projectors=(
                ProjectorState(red=255, green=64, blue=12, motor=180, laser=200),
                ProjectorState(red=0, green=220, blue=255, motor=95, laser=128),
            ),
        )
        encoded = encode_serial_line(frame)
        self.assertTrue(encoded.endswith("\n"))
        self.assertTrue(encoded.startswith("AS,42,"))
        self.assertEqual(decode_serial_line(encoded), frame)

    def test_serial_rejects_corrupted_crc(self) -> None:
        frame = SyncFrame(sequence=7, projectors=(ProjectorState(10, 20, 30, 40, 50),))
        line = encode_serial_line(frame)
        tampered = line.replace("20", "21", 1)
        with self.assertRaisesRegex(ValueError, "CRC mismatch"):
            decode_serial_line(tampered)

    def test_serial_rejects_bad_prefix_and_short_lines(self) -> None:
        with self.assertRaisesRegex(ValueError, "empty"):
            decode_serial_line("   ")
        with self.assertRaisesRegex(ValueError, "too short"):
            decode_serial_line("AS,1,2,3,AA")
        with self.assertRaisesRegex(ValueError, "invalid prefix"):
            decode_serial_line("XX,1,2,3,4,5,6,AA")

    def test_binary_udp_round_trip_and_corruption_check(self) -> None:
        frame = SyncFrame(
            sequence=255,
            projectors=(
                ProjectorState(12, 34, 56, 78, 90),
                ProjectorState(200, 100, 50, 25, 0),
            ),
        )
        packet = encode_binary_frame(frame)
        self.assertEqual(len(packet), 5 + 10 + 1)
        self.assertEqual(decode_binary_frame(packet), frame)

        flipped = bytearray(packet)
        flipped[7] ^= 0x01
        with self.assertRaisesRegex(ValueError, "CRC mismatch"):
            decode_binary_frame(bytes(flipped))

    def test_binary_rejects_wrong_version_and_sync(self) -> None:
        frame = SyncFrame(sequence=1, projectors=(ProjectorState(1, 2, 3, 4, 5),))
        packet = bytearray(encode_binary_frame(frame))
        packet[0] = 0x00
        with self.assertRaisesRegex(ValueError, "sync bytes"):
            decode_binary_frame(bytes(packet))

        packet = bytearray(encode_binary_frame(frame))
        packet[2] = 0x99
        with self.assertRaisesRegex(ValueError, "version"):
            decode_binary_frame(bytes(packet))

    def test_laser_master_safety_zeros_all_lasers(self) -> None:
        frame = SyncFrame(
            sequence=3,
            projectors=(
                ProjectorState(100, 120, 140, 80, 255),
                ProjectorState(200, 20, 10, 60, 180),
            ),
        )
        safe = frame.enforce_laser_safety(False)
        self.assertEqual(safe.projectors[0].laser, 0)
        self.assertEqual(safe.projectors[1].laser, 0)
        self.assertEqual(safe.projectors[0].red, 100)
        self.assertEqual(frame.enforce_laser_safety(True), frame)

    def test_out_of_range_channels_raise(self) -> None:
        with self.assertRaises(ValueError):
            ProjectorState(red=256)
        with self.assertRaises(ValueError):
            ProjectorState(laser=-1)
        with self.assertRaises(ValueError):
            ProjectorState(green=True)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
