"""Tests for lighting pattern strategies, laser safety, and timed automations."""

from __future__ import annotations

import unittest

from astrosync.audio.analyzer import AudioMetrics
from astrosync.patterns.automations import AutomationPlaylist, AutomationStep, default_showcase_playlist
from astrosync.patterns.engine import AVAILABLE_MODES, EngineSettings, PatternEngine, hex_to_rgb


class PatternTests(unittest.TestCase):
    def test_all_modes_produce_valid_frames_and_respect_laser_safety(self) -> None:
        engine = PatternEngine()
        audio = AudioMetrics(bass=0.85, mid=0.5, high=0.7, energy=0.72, beat=1.0)
        for mode in AVAILABLE_MODES:
            settings = EngineSettings(mode=mode, laser_master_enabled=False)
            safe_frame = engine.render_frame(1.5, audio, settings)
            self.assertEqual(len(safe_frame.projectors), 2)
            self.assertEqual(safe_frame.projectors[0].laser, 0)
            self.assertEqual(safe_frame.projectors[1].laser, 0)

            settings.laser_master_enabled = True
            armed_frame = engine.render_frame(1.5, audio, settings)
            self.assertGreater(armed_frame.projectors[0].laser, 0)
            self.assertGreater(armed_frame.projectors[1].laser, 0)

    def test_solid_mode_outputs_exact_manual_rgb(self) -> None:
        engine = PatternEngine(initial_mode="solid")
        settings = EngineSettings(mode="solid", laser_master_enabled=True)
        settings.projector_a.color = hex_to_rgb("#112233")
        settings.projector_a.brightness = 1.0
        settings.projector_b.color = hex_to_rgb("#FE8000")
        settings.projector_b.brightness = 0.5
        frame = engine.render_frame(0.0, AudioMetrics(), settings)
        self.assertEqual(frame.projectors[0].as_tuple()[:3], (0x11, 0x22, 0x33))
        self.assertEqual(frame.projectors[1].as_tuple()[:3], (127, 64, 0))

    def test_split_mode_drives_bass_and_melody_independently(self) -> None:
        engine = PatternEngine(initial_mode="split")
        settings = EngineSettings(mode="split", audio_reactivity=1.0)
        settings.projector_a.color = (255, 255, 255)
        settings.projector_b.color = (255, 255, 255)

        bass_only = engine.render_frame(0.0, AudioMetrics(bass=1.0, mid=0.0, high=0.0, beat=1.0), settings)
        self.assertGreater(bass_only.projectors[0].red, bass_only.projectors[1].red)

        high_only = engine.render_frame(0.0, AudioMetrics(bass=0.0, mid=0.9, high=1.0, beat=0.0), settings)
        self.assertGreater(high_only.projectors[1].red, high_only.projectors[0].red)

    def test_automation_playlist_cycles_across_durations(self) -> None:
        playlist = default_showcase_playlist()
        settings = EngineSettings(laser_master_enabled=False)
        idx0, step0 = playlist.apply(0.0, settings)
        self.assertEqual(idx0, 0)
        self.assertEqual(settings.mode, step0.mode)

        idx1, _ = playlist.apply(step0.duration_s + 0.1, settings)
        self.assertEqual(idx1, 1)

        idx_wrap, _ = playlist.apply(playlist.total_duration_s + 0.1, settings)
        self.assertEqual(idx_wrap, 0)
        self.assertFalse(settings.laser_master_enabled)

    def test_automation_step_rejects_bad_color_and_duration(self) -> None:
        with self.assertRaises(ValueError):
            AutomationStep(label="Bad", mode="ncs", duration_s=0)
        with self.assertRaises(ValueError):
            AutomationStep(label="Bad", mode="ncs", duration_s=5.0, color_a="not-hex")
        with self.assertRaises(ValueError):
            AutomationPlaylist([])


if __name__ == "__main__":
    unittest.main()
