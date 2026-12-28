"""Tests for pure-Python FFT audio band separation and beat detection."""

from __future__ import annotations

import math
import unittest

from astrosync.audio.analyzer import AudioAnalyzer
from astrosync.audio.sources import SynthDemoSource


def _sine_wave(freq_hz: float, sample_rate: int = 44100, length: int = 1024, amp: float = 0.8) -> list[float]:
    return [amp * math.sin(2.0 * math.pi * freq_hz * i / sample_rate) for i in range(length)]


class AnalyzerTests(unittest.TestCase):
    def test_frequency_bands_separate_bass_mid_and_high(self) -> None:
        bass_analyzer = AudioAnalyzer()
        bass_metrics = bass_analyzer.analyze(_sine_wave(60.0), now_s=1.0)
        self.assertGreater(bass_metrics.bass, bass_metrics.mid * 2.0)
        self.assertGreater(bass_metrics.bass, bass_metrics.high * 2.0)

        mid_analyzer = AudioAnalyzer()
        mid_metrics = mid_analyzer.analyze(_sine_wave(700.0), now_s=1.0)
        self.assertGreater(mid_metrics.mid, mid_metrics.bass * 2.0)
        self.assertGreater(mid_metrics.mid, mid_metrics.high * 2.0)

        high_analyzer = AudioAnalyzer()
        high_metrics = high_analyzer.analyze(_sine_wave(5500.0), now_s=1.0)
        self.assertGreater(high_metrics.high, high_metrics.bass * 2.0)
        self.assertGreater(high_metrics.high, high_metrics.mid * 2.0)

    def test_beat_trigger_fires_on_bass_drop_and_respects_cooldown(self) -> None:
        analyzer = AudioAnalyzer(beat_cooldown_s=0.25)
        silence = [0.0] * 1024
        for i in range(10):
            analyzer.analyze(silence, now_s=i * 0.02)

        hit = analyzer.analyze(_sine_wave(65.0, amp=0.9), now_s=0.50)
        self.assertEqual(hit.beat, 1.0)

        # Immediate second hit inside cooldown must decay rather than re-trigger to 1.0.
        within_cooldown = analyzer.analyze(_sine_wave(65.0, amp=0.95), now_s=0.55)
        self.assertLess(within_cooldown.beat, 1.0)

    def test_silence_decays_cleanly_and_matrix_bars_stay_in_bounds(self) -> None:
        analyzer = AudioAnalyzer()
        loud = analyzer.analyze(_sine_wave(60.0, amp=0.95), now_s=0.2)
        self.assertTrue(all(0 <= bar <= 5 for bar in loud.matrix_bars()))

        decayed = loud
        for i in range(25):
            decayed = analyzer.analyze([], now_s=0.3 + i * 0.02)
        self.assertLess(decayed.energy, loud.energy * 0.1)

    def test_synth_demo_source_produces_normalized_audio(self) -> None:
        src = SynthDemoSource(sample_rate=44100, bpm=128.0)
        samples = src.read_samples(2048)
        self.assertEqual(len(samples), 2048)
        self.assertTrue(all(-1.0 <= s <= 1.0 for s in samples))
        self.assertGreater(max(abs(s) for s in samples), 0.3)


if __name__ == "__main__":
    unittest.main()
