"""Real-time FFT analyzer tailored for NCS-style lighting reactions.

Uses a pure-Python radix-2 FFT so the entire framework runs on any machine
without native dependencies, splitting each audio window into:
- bass (20-140 Hz): kick drums and sub drops
- mid (140-2000 Hz): synths, snares, and vocals
- high (2000-10000 Hz): hi-hats and shimmer
plus an adaptive beat pulse and 8/5-bar spectrum snapshots.
"""

from __future__ import annotations

import cmath
import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AudioMetrics:
    """Normalized (0.0-1.0) audio features produced once per frame."""

    bass: float = 0.0
    mid: float = 0.0
    high: float = 0.0
    energy: float = 0.0
    beat: float = 0.0
    spectrum: tuple[float, ...] = (0.0,) * 8

    def matrix_bars(self) -> tuple[int, int, int, int, int]:
        """Compress the spectrum into five 0-5 bar heights for a micro:bit 5x5 grid."""
        groups = [
            self.bass,
            (self.bass * 0.45 + self.mid * 0.55),
            self.mid,
            (self.mid * 0.4 + self.high * 0.6),
            self.high,
        ]
        return tuple(max(0, min(5, int(round(level * 5.0)))) for level in groups)

    def as_dict(self) -> dict[str, object]:
        return {
            "bass": round(self.bass, 4),
            "mid": round(self.mid, 4),
            "high": round(self.high, 4),
            "energy": round(self.energy, 4),
            "beat": round(self.beat, 4),
            "spectrum": [round(val, 4) for val in self.spectrum],
            "matrix": list(self.matrix_bars()),
        }


def _clamp01(value: float) -> float:
    if value <= 0.0:
        return 0.0
    if value >= 1.0:
        return 1.0
    return value


def fft_radix2(samples: list[complex]) -> list[complex]:
    """Iterative Cooley-Tukey radix-2 FFT for power-of-two input lengths."""
    n = len(samples)
    if n <= 1:
        return list(samples)
    if n & (n - 1):
        raise ValueError(f"FFT length must be a power of two, got {n}")

    # Reorder elements by bit-reversed index so butterfly stages run in place.
    values = list(samples)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            values[i], values[j] = values[j], values[i]

    length = 2
    while length <= n:
        half = length >> 1
        angle_step = -2.0 * math.pi / length
        w_step = cmath.rect(1.0, angle_step)
        for start in range(0, n, length):
            w = 1.0 + 0.0j
            for offset in range(half):
                even = values[start + offset]
                odd = w * values[start + offset + half]
                values[start + offset] = even + odd
                values[start + offset + half] = even - odd
                w *= w_step
        length <<= 1
    return values


class AudioAnalyzer:
    """Turns raw mono float samples (-1.0..1.0) into smoothed NCS-ready metrics."""

    def __init__(
        self,
        sample_rate: int = 44100,
        fft_size: int = 1024,
        attack: float = 0.72,
        release: float = 0.22,
        beat_cooldown_s: float = 0.20,
    ) -> None:
        if fft_size < 64 or (fft_size & (fft_size - 1)):
            raise ValueError(f"fft_size must be a power of two >= 64, got {fft_size}")
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self.attack = attack
        self.release = release
        self.beat_cooldown_s = beat_cooldown_s

        # Hann window reduces spectral leakage between nearby frequency bins.
        self._window = [
            0.5 * (1.0 - math.cos((2.0 * math.pi * i) / (fft_size - 1)))
            for i in range(fft_size)
        ]
        self._bass = 0.0
        self._mid = 0.0
        self._high = 0.0
        self._beat = 0.0
        self._spectrum = [0.0] * 8
        self._bass_history: deque[float] = deque(maxlen=42)
        self._last_beat_time = -10.0

        # Precompute frequency bin ranges for the 8 spectrum display bands.
        freq_edges = [25, 65, 130, 260, 520, 1100, 2400, 5200, 11000]
        hz_per_bin = sample_rate / fft_size
        self._bar_bins: list[tuple[int, int]] = []
        for low_hz, high_hz in zip(freq_edges[:-1], freq_edges[1:], strict=True):
            start = max(1, int(low_hz / hz_per_bin))
            end = min(fft_size // 2, max(start + 1, int(high_hz / hz_per_bin)))
            self._bar_bins.append((start, end))

    def _band_level(self, magnitudes: list[float], low_hz: float, high_hz: float) -> float:
        hz_per_bin = self.sample_rate / self.fft_size
        start = max(1, int(low_hz / hz_per_bin))
        end = min(len(magnitudes), max(start + 1, int(high_hz / hz_per_bin)))
        peak = max(magnitudes[start:end], default=0.0)
        mean = sum(magnitudes[start:end]) / max(1, end - start)
        return 0.65 * peak + 0.35 * mean

    def _smooth(self, current: float, target: float) -> float:
        rate = self.attack if target > current else self.release
        return _clamp01(current + (target - current) * rate)

    def analyze(self, samples: list[float], now_s: float) -> AudioMetrics:
        """Analyze one mono sample window and return smoothed lighting metrics."""
        if not samples:
            return self._decay_only()

        if len(samples) < self.fft_size:
            padded = list(samples) + [0.0] * (self.fft_size - len(samples))
        else:
            padded = samples[-self.fft_size :]

        windowed = [complex(sample * win, 0.0) for sample, win in zip(padded, self._window, strict=True)]
        spectrum_complex = fft_radix2(windowed)
        half = self.fft_size // 2
        norm = 2.0 / max(1.0, sum(self._window))
        magnitudes = [abs(spectrum_complex[i]) * norm for i in range(half)]

        # Gentle compression keeps quiet details visible without clipping loud drops.
        raw_bass = _clamp01(math.pow(self._band_level(magnitudes, 20.0, 140.0) * 1.9, 0.85))
        raw_mid = _clamp01(math.pow(self._band_level(magnitudes, 140.0, 2000.0) * 2.8, 0.82))
        raw_high = _clamp01(math.pow(self._band_level(magnitudes, 2000.0, 10000.0) * 4.5, 0.78))

        self._bass = self._smooth(self._bass, raw_bass)
        self._mid = self._smooth(self._mid, raw_mid)
        self._high = self._smooth(self._high, raw_high)

        avg_bass = sum(self._bass_history) / len(self._bass_history) if self._bass_history else 0.0
        self._bass_history.append(raw_bass)

        # Trigger a beat only when bass surges meaningfully above recent history.
        is_hit = (
            raw_bass > 0.30
            and raw_bass > avg_bass * 1.32 + 0.08
            and (now_s - self._last_beat_time) >= self.beat_cooldown_s
        )
        if is_hit:
            self._beat = 1.0
            self._last_beat_time = now_s
        else:
            self._beat = _clamp01(self._beat * 0.80)

        new_bars: list[float] = []
        for idx, (start, end) in enumerate(self._bar_bins):
            gain = 1.9 + idx * 0.45
            raw_bar = _clamp01(math.pow(max(magnitudes[start:end], default=0.0) * gain, 0.8))
            smoothed = self._smooth(self._spectrum[idx], raw_bar)
            self._spectrum[idx] = smoothed
            new_bars.append(smoothed)

        energy = _clamp01(0.50 * self._bass + 0.32 * self._mid + 0.18 * self._high)
        return AudioMetrics(
            bass=self._bass,
            mid=self._mid,
            high=self._high,
            energy=energy,
            beat=self._beat,
            spectrum=tuple(new_bars),
        )

    def _decay_only(self) -> AudioMetrics:
        self._bass = self._smooth(self._bass, 0.0)
        self._mid = self._smooth(self._mid, 0.0)
        self._high = self._smooth(self._high, 0.0)
        self._beat = _clamp01(self._beat * 0.80)
        self._spectrum = [self._smooth(bar, 0.0) for bar in self._spectrum]
        energy = _clamp01(0.50 * self._bass + 0.32 * self._mid + 0.18 * self._high)
        return AudioMetrics(
            bass=self._bass,
            mid=self._mid,
            high=self._high,
            energy=energy,
            beat=self._beat,
            spectrum=tuple(self._spectrum),
        )
